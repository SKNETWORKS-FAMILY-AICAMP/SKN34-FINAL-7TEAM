"""Read approved examples for the kiosk, with a frozen input during a paired evaluation."""
import json
import logging
import os
import re
import sqlite3
import unicodedata
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path

from psycopg import Error as PostgresError

from .review_postgres import connect_postgres, postgres_url
from .vector_client import embedding_text, feedback_scores

# 의미 점수만 높고 글자·핵심 단서가 거의 겹치지 않는 후보는 의미 점수를 깎는다.
# 임베딩 모델이 일부 짧은 문장을 거의 모든 질문과 가깝다고 계산하는 허브 현상을 줄이기 위함이다.
# DENSE_MIN_LEXICAL이 None이면 깎지 않고, UNSUPPORTED_DENSE_WEIGHT가 0이면 완전히 버린다.
DENSE_MIN_LEXICAL = 0.05
SUPERSEDE_MIN = 0.25  # 감독 정답과 문자 2-gram 유사도가 이 이상인 자동 승인 사례는 예시에서 제외
UNSUPPORTED_DENSE_WEIGHT = 0  # 2026-12-02 비교: 0.5→적중률 86.3%지만 허브 잔존, 0→85.3%이고 허브 제거

_snapshot = ContextVar("feedback_snapshot", default=None)
_trace = ContextVar("feedback_trace", default=None)
_trial = ContextVar("feedback_trial", default=None)
_top_k = ContextVar("feedback_top_k", default=3)
_dense = ContextVar("feedback_dense", default=False)  # 사례 일부만 넣을 때도 실제 서비스처럼 벡터 유사도를 쓸지 (RAG 곡선 시험지)


def normalized(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def read_approved():
    if postgres_url():
        with connect_postgres() as con:
            con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            return approved_from(con, {"run_approvals", "reviews", "review_training_keys"})
    default = Path(__file__).resolve().parents[2] / "review_data/reviews.sqlite3"
    path = Path(os.environ.get("CAIFE_REVIEW_DB", default))
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as con:
        con.execute("BEGIN")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return approved_from(con, tables)


def approved_from(con, tables):
    result = []
    if "run_approvals" in tables:
        result = [{"id":rid, **json.loads(example)} for rid, example in con.execute(
            "SELECT run_id,example FROM run_approvals ORDER BY run_id")]
    if {"reviews","review_training_keys"} <= tables:
        for key, text, action, reply, note in con.execute("""SELECT question_key,question,
            expected_action,expected_answer,comment FROM reviews JOIN review_training_keys USING(question_key)
            WHERE status='승인' ORDER BY question_key"""):
            result.append({"id":key, "text":text, "expected":action[:400], "reply":reply[:250], "guidance":note[:400]})
    return result


@contextmanager
def feedback_scope(examples=None, trial=None, top_k=None, dense=False):
    ids = []
    dense_token = _dense.set(dense)
    top_token = _top_k.set(top_k or _top_k.get())
    trial_token = _trial.set(trial)
    token = _snapshot.set(examples)
    trace = _trace.set(ids)
    try:
        yield ids
    finally:
        _trace.reset(trace)
        _snapshot.reset(token)
        _trial.reset(trial_token)
        _top_k.reset(top_token)
        _dense.reset(dense_token)


def trial_feedback():
    return _trial.get()


def grams(text):
    word = re.sub(r"(주세요|주실래요|주십시오|해주오|주셔요|주이소|해주세요|부탁해요)[.!?]*$", "", normalized(embedding_text(text)))
    return {word[i:i+2] for i in range(len(word)-1)}


# Compare the meaning-bearing fragments as well as the literal wording.
CUES = (
    r"줄여|줄이|만남|만해|잔으로|개로|잔만|개만|정정|수량",
    r"하나더|한잔더|보태|늘려|추가", r"빼|취소|지워|없애|안먹",
    r"영업|문닫|몇시|마감", r"카페인|디카페인", r"결제|계산",
    r"포크|빨대|직원", r"보여|목록|띄워", r"뜨거|따뜻|아이스|차갑",
)


def cart_signature(lines):
    return sorted((row.get("menu_id") or row.get("id") or "", row.get("quantity", 0),
                   tuple(sorted(row.get("option_ids") or row.get("options") or []))) for row in lines)


def select_examples(text, state, history):
    semantic = {}
    rows = _snapshot.get()
    if rows is None:
        try:
            rows = read_approved()
        except (sqlite3.Error, PostgresError, OSError, ValueError):
            logging.getLogger(__name__).exception("Approved example lookup failed")
            return []
        try:
            semantic = feedback_scores(text, rows)
        except (OSError, ValueError, KeyError, TypeError):
            logging.getLogger(__name__).debug("Dense search unavailable; using lexical matching")
    elif _dense.get():
        try:
            semantic = feedback_scores(text, rows)
        except (OSError, ValueError, KeyError, TypeError):
            logging.getLogger(__name__).debug("Dense search unavailable; using lexical matching")
    query = normalized(text)
    query_grams = grams(text)
    cues = {i for i, expr in enumerate(CUES) if re.search(expr, query)}
    context = grams(" ".join(x["text"] for x in history[-2:]))
    ranked = []
    for row in rows:
        candidate = normalized(row["text"])
        features = grams(row["text"])
        lexical = len(query_grams & features) / max(1, len(query_grams | features))
        shared_cue = any(re.search(CUES[i], candidate) for i in cues)
        similarity = semantic.get(row["id"], 0)
        if DENSE_MIN_LEXICAL is not None and query != candidate and not shared_cue and lexical < DENSE_MIN_LEXICAL:
            similarity *= UNSUPPORTED_DENSE_WEIGHT
        if query != candidate and lexical < .13 and not shared_cue and not similarity:
            continue
        score = 2 * (query == candidate) + lexical + .35 * shared_cue + .25 * (row.get("authority") == "human")
        score += 1.5 * similarity
        before = row.get("before", {})
        if before:
            score += .16 * (bool(before.get("cart")) == bool(state["cart"]))
            score += .35 * (cart_signature(before.get("cart", [])) == cart_signature(state["cart"]))
            score += .1 * (before.get("phase") == state["phase"])
        score += .1 * len(context & features) / max(1,len(context | features))
        ranked.append((score, row.get("authority") == "human", row))
    ordered = [row for _, _, row in sorted(ranked, key=lambda hit: (hit[0], hit[1]), reverse=True)]
    # 감독자 정답이 있으면 그와 비슷한 자동 승인 사례는 예시에서 뺀다(상충하는 옛 응대가 함께 뽑히지 않게).
    humans = [(grams(row["text"]), row.get("intent")) for row in ordered if row.get("authority") == "human"]
    def superseded(row):
        if row.get("authority") == "human" or not humans:
            return False
        features = grams(row["text"])
        return any(len(features & g) / max(1, len(features | g)) >= SUPERSEDE_MIN
                   and (not intent or not row.get("intent") or intent == row.get("intent")) for g, intent in humans)
    selected = [row for row in ordered if not superseded(row)][:_top_k.get()]
    if _trace.get() is not None:
        _trace.get().extend(row["id"] for row in selected)
    return [{k:(v[:600] if isinstance(v,str) else v) for k,v in row.items() if k != "id"}
            for row in selected]
