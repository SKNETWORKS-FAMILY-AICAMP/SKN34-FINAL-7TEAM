import json
import os
import logging
import subprocess
import sys
import threading
from contextlib import closing, contextmanager
from time import perf_counter
from pathlib import Path
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from store import DB_ERRORS, ROOT, connect
from review_records import (
    DASHBOARD_MEMBERSHIP, EVENT_SCHEMA, JOIN, PENDING, RERUN_PASSED,
    attention, record_decision, review_events, stage_times,
)
from final_answer import CORRECTION_PROTOCOL, FinalAnswer, correction_fields, interpret, resolve_plan, revision
from run_cases import CASES, case_spec
from question_scenarios import OPEN_KIND, make_questions

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts/preprocessing"))
from backend.app.assistant_turn import OrderAssistantTurn, assistant_turn, catalog_context
from backend.app.openai_order import REPLY_PROTOCOL, RESPONSE_BOUNDARIES
from backend.app.menus import get_menus
from backend.app.provider_usage import observe_usage, before_request
from batch_meter import settle, price_nanodollars, review_model
from backend.app.review_feedback import feedback_scope
from holdout import RESERVED

router = APIRouter(prefix="/api/runs")
GPT_USAGE_TABLE = """CREATE TABLE IF NOT EXISTS review_gpt_usage(
 response_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, role TEXT NOT NULL,
 input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, total_tokens INTEGER NOT NULL,
 recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);"""
SCHEMA = """
CREATE TABLE IF NOT EXISTS pending_model_updates(run_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS triage_log(
 run_id TEXT PRIMARY KEY, disposition TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS paired_evaluations(id TEXT PRIMARY KEY, report TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS review_training_keys(question_key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS kiosk_runs(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL, status TEXT NOT NULL,
 detail TEXT NOT NULL, parent TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_kiosk_runs_parent ON kiosk_runs(parent);
""" + GPT_USAGE_TABLE + """
CREATE TABLE IF NOT EXISTS review_gpt_prices(
 response_id TEXT PRIMARY KEY, model TEXT NOT NULL, cached_input INTEGER, nanodollars INTEGER);
CREATE TABLE IF NOT EXISTS run_approvals(
 run_id TEXT PRIMARY KEY, text TEXT NOT NULL, intent TEXT, kind TEXT NOT NULL, feedback TEXT NOT NULL,
 sample_key TEXT UNIQUE NOT NULL, example TEXT NOT NULL, model_id INTEGER);
CREATE TABLE IF NOT EXISTS run_models(id INTEGER PRIMARY KEY, report TEXT NOT NULL, artifact BLOB NOT NULL);
"""


def db():
    con = connect()
    if getattr(con, "postgres", False):
        return con
    try:
        con.executescript(SCHEMA + EVENT_SCHEMA)
        if legacy_usage_roles(con):
            with con:
                con.execute("BEGIN IMMEDIATE")
                if legacy_usage_roles(con):
                    con.execute("ALTER TABLE review_gpt_usage RENAME TO review_gpt_usage_legacy")
                    con.execute(GPT_USAGE_TABLE)
                    con.execute("""INSERT INTO review_gpt_usage
                        SELECT response_id,run_id,role,input_tokens,output_tokens,total_tokens,recorded_at
                        FROM review_gpt_usage_legacy""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_usage_by_run ON review_gpt_usage(run_id,role)")
        return con
    except BaseException:
        con.close()
        raise


def legacy_usage_roles(con):
    schema = con.execute("SELECT sql FROM sqlite_master WHERE name='review_gpt_usage'").fetchone()[0]
    return "check(rolein(" in "".join(schema.lower().split()) and "final_evaluator" not in schema.lower()


def encode(value):
    return json.dumps(value, ensure_ascii=False)


class Execution(BaseModel):
    id: UUID
    kind: str
    text: str = Field(default="", max_length=500)
    generate: bool = False
    parent: UUID | None = None
    evaluate_saved: bool = False


class ReviewNote(BaseModel):
    feedback: str = Field(default="", max_length=600)


class Approval(BaseModel):
    kind: str
    quantity: int | None = Field(default=None, ge=1, le=9)
    feedback: str = Field(default="", max_length=600)


@contextmanager
def timed(detail, role):
    started = perf_counter()
    try:
        yield
    finally:
        detail.setdefault("timings_ms", {})[role] = round((perf_counter() - started) * 1000)


def meter(run_id, role, document):
    usage = document.get("usage")
    if not isinstance(usage, dict) or not document.get("id"):
        raise ValueError("GPT 사용 내역이 반환되지 않았습니다.")
    numbers = [usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")]
    if not all(type(n) is int and n >= 0 for n in numbers):
        raise ValueError("GPT 토큰 기록이 불완전합니다.")
    with closing(db()) as con, con:
        inserted = con.execute("""INSERT INTO review_gpt_usage
            (response_id,run_id,role,input_tokens,output_tokens,total_tokens) VALUES (?,?,?,?,?,?)
            ON CONFLICT(response_id) DO NOTHING""",
                    (document["id"], run_id, role, *numbers))
        if inserted.rowcount:
            model = document.get("model") or review_model(role)
            cached = (usage.get("input_tokens_details") or {}).get("cached_tokens")
            if type(cached) is not int or not 0 <= cached <= numbers[0]:
                cached = None
            cost = price_nanodollars(model, numbers[0], numbers[1], cached)
            con.execute("INSERT INTO review_gpt_prices VALUES (?,?,?,?)", (document["id"],model,cached,cost))
            settle(con, cost)


def agent(run_id, role, instructions, payload, fields, max_output=350, definitions=None):
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise ValueError("리뷰 서비스에 GPT API 키가 설정되어 있지 않습니다.")
    schema = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    if definitions:
        schema["$defs"] = definitions
    data = {"model": review_model(role), "store": False,
            "instructions": instructions, "input": encode(payload), "max_output_tokens": max_output,
            "text": {"format": {"type": "json_schema", "name": role, "strict": True, "schema": schema}}}
    if data["model"].startswith(("gpt-5.4", "gpt-6.")):
        data["reasoning"] = {"effort": "medium"}
        # The Responses API counts reasoning and visible JSON in the same limit.
        data["max_output_tokens"] += 2400
    before_request(data)
    request = Request("https://api.openai.com/v1/responses", data=encode(data).encode(), headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urlopen(request, timeout=120) as response:
        document = json.load(response)
    meter(run_id, role, document)
    if document.get("status") != "completed":
        raise ValueError("GPT 응답이 완료되지 않았습니다.")
    result = json.loads("".join(part["text"] for item in document["output"] for part in item.get("content", [])
                              if part.get("type") == "output_text"))
    if role == "question_generator":
        result["generation_receipt"] = {"response_id":document["id"],"model":document.get("model") or data["model"]}
    return result


def replay(items, initial, text, decision=None, context=None):
    p = subprocess.run(["node", str(Path(__file__).with_name("kiosk_replay.mjs"))],
                       input=encode(dict(items=items, initial=initial, text=text, decision=decision, context=context or {})),
                       encoding="utf-8", capture_output=True, timeout=15,
                       env={**os.environ, "CAIFE_PROJECT_ROOT": str(ROOT), "OPENAI_API_KEY": ""})
    if p.returncode:
        raise ValueError("키오스크가 행동 적용을 거부했습니다.")
    return json.loads(p.stdout)


def saved(row):
    values = dict(row)
    values.pop("rowid", None)
    return {**values, "detail": json.loads(row["detail"]), "revision": revision(row["approved_example"])}


@router.get("")
def dashboard(view: str = "", page: int = 1, result: str = ""):
    with closing(db()) as con:
        con.execute("BEGIN")
        if getattr(con, "postgres", False):
            # For this short query, compiling the plan costs more than running it.
            con.execute("SET LOCAL jit = off")
        clauses, args = [], []
        if view in ("평가 대기", "내 검토 대기"):
            clauses.append("q.pending")
        elif view == "평가 기록":
            clauses.append("q.history")
        elif view and view != "전체":
            clauses.append("q.status=?")
            args.append(view)
        if result == "내 평가":
            clauses.append("q.human_reviewed")
        elif result == "자동 통과":
            clauses.append("q.status='통과' AND NOT q.human_reviewed")
        elif result == "직원 안내 통과":
            # 등록 자료로 도울 수 있었는데 직원에게 넘긴 자동 통과를 다시 보기 위한 필터
            clauses.append("q.status='통과' AND NOT q.human_reviewed AND q.id IN (SELECT id FROM kiosk_runs "
                           "WHERE json_extract(detail,'$.message') LIKE '%직원%')")
        elif result == "범위 밖 통과":
            # 카페와 무관한 질문(guardrail)인데 자동 통과한 사례: 외부 해결책을 안내한 승인 예시를 다시 보기 위한 필터
            clauses.append("q.status='통과' AND NOT q.human_reviewed AND q.id IN (SELECT id FROM kiosk_runs "
                           "WHERE json_extract(detail,'$.generation.scope')='guardrail')")
        elif result == "유사 재평가":
            # 다른 사례의 정답 승인으로 다시 평가된 질문과, 그 원본 정답 사례
            clauses.append("q.id IN (SELECT id FROM kiosk_runs WHERE json_extract(detail,'$.similar_link.source') IS NOT NULL "
                           "OR json_extract(detail,'$.similar_reevaluated') IS NOT NULL)")
        elif result:
            clauses.append("q.status=?")
            args.append(result)
        predicate = " AND ".join(clauses) if clauses else "TRUE"
        matched, waiting, history_count = con.execute(
            DASHBOARD_MEMBERSHIP + f"""SELECT COUNT(*) FILTER (WHERE {predicate}),
            COUNT(*) FILTER (WHERE q.pending), COUNT(*) FILTER (WHERE q.history) FROM queue q""", args
        ).fetchone()
        last_page = max(1, (matched+49)//50)
        page = min(last_page,max(page,1))
        limit = " LIMIT 50 OFFSET ?" if view else ""
        runs = [saved(r) for r in con.execute(
            DASHBOARD_MEMBERSHIP + f""", visible AS (
                SELECT q.* FROM queue q WHERE {predicate} ORDER BY q.run_order DESC {limit}
            ) SELECT r.*,unixepoch(r.created) AS started_epoch,q.human_reviewed,
                     {RERUN_PASSED} AS rerun_passed,q.case_completed,a.feedback,a.example AS approved_example,
                     a.kind AS approved_kind,a.model_id,t.disposition,t.note AS triage_note
                {JOIN} JOIN visible q ON q.id=r.id ORDER BY q.run_order DESC""",
            args+([50*(page-1)] if view else []),
        )]
        review_events(con, runs)
        by_id = {run["id"]: run for run in runs}
        if by_id:
            placeholders = ",".join("?" for _ in by_id)
            for attempt in con.execute(f"""SELECT r.id,r.parent,r.status,r.detail,t.disposition,t.note FROM kiosk_runs r
                LEFT JOIN triage_log t ON t.run_id=r.id WHERE r.parent IN ({placeholders})
                AND json_extract(r.detail,'$.trial_kind') IS NOT NULL ORDER BY r.rowid""", tuple(by_id)):
                info = json.loads(attempt["detail"])
                kind = info["trial_kind"]
                by_id[attempt["parent"]][kind + "_retry"] = {
                    "id": attempt["id"], "status": attempt["status"], "disposition": attempt["disposition"], "note": attempt["note"],
                    **{key: info.get(key) for key in ("feedback", "message", "actions", "after", "names", "reason", "error")},
                }
        aggregates = """SUM(input_tokens) AS input,
            SUM(CASE WHEN p.response_id IS NULL THEN input_tokens*400 + output_tokens*1600
                ELSE p.nanodollars END) AS nanodollars,
            SUM(CASE WHEN p.response_id IS NOT NULL AND p.nanodollars IS NULL THEN 1 ELSE 0 END) AS unpriced,
            SUM(CASE WHEN p.cached_input IS NULL THEN 1 ELSE 0 END) AS cache_unknown,
            SUM(output_tokens) AS output,SUM(total_tokens) AS total"""
        usage_source = " FROM review_gpt_usage u LEFT JOIN review_gpt_prices p USING(response_id)"
        ids = [r["id"] for r in runs]
        ids += [run[key]["id"] for run in runs for key in ("auto_retry", "human_retry") if key in run]
        ids += ["final:" + rid for rid in ids]
        scope = " WHERE run_id IN ("+",".join("?" for _ in ids)+")" if ids else " WHERE FALSE"
        tokens = [dict(r) for r in con.execute("SELECT run_id,role,MAX(unixepoch(u.recorded_at)) AS received_epoch,"+aggregates+usage_source+
                   (scope if view else "")+" GROUP BY run_id,role", ids if view else [])]
        receipts = {}
        for usage in tokens:
            receipts.setdefault(usage["run_id"], {})[usage["role"]] = usage["received_epoch"]
        for run in runs:
            run["stage_times"] = stage_times(run, receipts.get(run["id"], {}))
            run["attention"] = attention(run)
        usage_total = dict(con.execute("SELECT "+aggregates+usage_source).fetchone())
        counts = dict(con.execute("SELECT status,COUNT(*) FROM kiosk_runs GROUP BY status"))
        model = con.execute("SELECT id,report FROM run_models ORDER BY id DESC LIMIT 1").fetchone()
    return {"cases": {k: {"title":v[0], "example":v[1]} for k,v in CASES.items()}, "runs":runs,
            "counts":counts,"waiting":waiting,"history_count":history_count,"page":page,"last_page":last_page,"usage_total":usage_total,
            "usage":tokens, "model": {"id":model["id"], **json.loads(model["report"])} if model else None}


@router.post("")
def execute(body: Execution):
    return execute_case(body)


def generate_questions(run_id, items, size):
    with closing(db()) as con:
        recent = [r[0] for r in con.execute("""SELECT json_extract(detail,'$.title') FROM kiosk_runs
            WHERE parent IS NULL AND json_extract(detail,'$.generation.scope')='cafe'
            ORDER BY rowid DESC LIMIT 8""")]
    from backend.app.assistant_evidence import OrderEvidence
    repository = OrderEvidence.from_storage()
    store_topics = [fact["topic"] for fact in repository.store.values() if isinstance(fact.get("topic"), str)]
    return make_questions(agent, run_id, items, size, recent, store_topics=store_topics)


def execute_case(body, spec_override=None, bulk=False, correction=None, auto_feedback=None, human_feedback=None, probe=None):
    """probe에 참고 사례 목록을 주면 RAG 곡선 시험용으로 그 사례만 참고해 응대·판정하고, 기록·자동 승인·교정 없이 결과만 돌려준다."""
    rid = str(body.id)
    if body.kind not in CASES and not (body.kind == OPEN_KIND and (spec_override or body.parent or body.generate)):
        raise HTTPException(422, "지원하지 않는 상황입니다.")
    text = body.text.strip() or (CASES[body.kind][1] if body.kind in CASES else "")
    detail = {}
    revised_expected = None
    saved_execution = None
    next_correction = None
    human_trial = human_feedback is not None
    if body.evaluate_saved and not body.parent:
        raise HTTPException(422, "다시 평가할 실패 사례를 선택해 주세요.")
    if auto_feedback:
        detail.update(trial_kind="auto", feedback=auto_feedback)
    elif human_trial:
        detail["trial_kind"] = "human"
    with closing(db()) as con, con:
        if body.parent:
            parent = con.execute("SELECT * FROM kiosk_runs WHERE id=?", (str(body.parent),)).fetchone()
            if not parent:
                raise HTTPException(404, "이전 실행을 찾지 못했습니다.")
            approval = con.execute("SELECT * FROM run_approvals WHERE run_id=?", (str(body.parent),)).fetchone()
            prior = json.loads(parent["detail"])
            if body.evaluate_saved:
                if parent["status"] != "실패" or not all(key in prior for key in ("initial", "before", "after", "message", "actions")):
                    raise HTTPException(422, "재평가할 기존 응대 기록이 없습니다.")
                saved_execution = prior
            if "initial" in prior:
                spec_override = {k:prior[k] for k in ("initial","expected","names","example","intent","title","rubric","generation","preserve_state") if k in prior}
            body.kind = approval["kind"] if approval else parent["kind"]
            text = parent["text"]
            body.generate = False
            answer = correction["answer"] if correction else (json.loads(approval["example"]) if approval else None)
            revised_expected = answer["expected"] if answer else prior.get("expected")
            detail["feedback"] = auto_feedback or human_feedback or (approval["feedback"] if approval else "")
            if correction and spec_override is not None:
                spec_override["intent"] = answer["intent"]
            if human_trial or (answer and answer.get("authority") == "human"):
                detail["human_reference"] = {k: answer[k] for k in ("actions", "reply", "intent")}
                detail["human_reference"]["guidance"] = human_feedback if human_trial else answer["guidance"]
                if spec_override is not None:
                    spec_override["intent"] = answer["intent"]
        if probe is None:
            inserted = con.execute("""INSERT INTO kiosk_runs(id,kind,text,status,detail,parent)
                VALUES (?,?,?,'진행 중',?,?) ON CONFLICT(id) DO NOTHING""", (rid,body.kind,text,encode(detail),str(body.parent) if body.parent else None))
            if not inserted.rowcount:
                return {"id":rid}
    status = "오류"
    can_retry = probe is None and correction is None and "human_reference" not in detail
    try:
        items = get_menus()["items"]
        if body.generate:
            with timed(detail, "question"):
                generated = generate_questions(rid, items, 1)[0]
            body.kind, text, spec_override = generated["kind"], generated["text"], generated["spec"]
        spec = spec_override or case_spec(body.kind, items)
        if revised_expected:
            spec["expected"] = revised_expected
        detail.update(spec)
        prepared = replay(items, spec["initial"], text)
        detail["before"] = prepared["before"]
        if spec.get("preserve_state") and revised_expected is None:
            spec["expected"] = detail["expected"] = {**prepared["before"], "large_text": prepared["turn"]["state"]["large_text"]}
        if saved_execution is not None:
            if detail["before"] != saved_execution["before"]:
                raise ValueError("현재 메뉴 자료로 이전 주문 상태를 재현하지 못했습니다.")
            detail["reused_action"] = True
            detail["source"] = saved_execution.get("source", "recorded")
            detail["actions"] = saved_execution["actions"]
            detail["planned_actions"] = saved_execution.get("planned_actions")
            actual = {key: saved_execution[key] for key in ("after", "message")}
        elif correction:
            if detail["before"] != correction["before"]:
                raise ValueError("교정안을 작성한 주문 상태를 재현하지 못했습니다.")
            decision = correction["decision"]
            detail.update(source="final_evaluator", actions=decision["actions"], planned_actions=correction["answer"]["actions"])
            with timed(detail, "action"):
                actual = replay(items, spec["initial"], text, decision)
        else:
            with timed(detail, "action"):
                with feedback_scope(probe, dense=probe is not None) as example_ids, observe_usage(lambda doc: meter(rid, "action_generator", doc)):
                    decision = assistant_turn(OrderAssistantTurn.model_validate(prepared["turn"]))
                detail["examples_used"] = example_ids
                detail["source"] = decision.get("source","rules")
                detail["actions"] = decision.get("actions", [])
                if "planned_actions" in decision:
                    detail["planned_actions"] = decision["planned_actions"]
                if detail["source"] not in {"openai", "local_information"}:
                    raise ValueError("GPT 행동 응답을 받지 못했습니다. 리뷰 서비스의 API 설정과 연결 상태를 확인해 주세요.")
                actual = replay(items, spec["initial"], text, decision)
        detail.update(actual)
        affected = {r["id"] for r in actual["after"]["cart"]}
        detail["names"].update({i["id"]: i["name"] for i in items if i["id"] in affected})
        from run_cases import same_state
        mismatch = same_state(actual["after"],spec["expected"])
        detail["mismatch"] = mismatch
        from backend.app.assistant_evidence import OrderEvidence
        from backend.app.assistant_turn import public_context
        repository = OrderEvidence.from_storage()
        state = prepared["turn"]["state"]
        evidence = repository.select(text, [], state)
        mentioned_in_reply = repository.select(actual["message"], [], state)["menus"]
        evidence["menus"] += mentioned_in_reply
        registered_facts = public_context(repository, evidence, items, [], state)
        visible_category = actual["after"]["category"]
        if visible_category != "전체":
            variants = {}
            for item in items:
                if visible_category in item.get("categories", []):
                    temperatures = variants.setdefault(item["name"], set())
                    if item.get("temperature"):
                        temperatures.add(item["temperature"])
            registered_facts["visible_category"] = {
                "name": visible_category,
                "registered_menus": {name: sorted(temperatures) for name, temperatures in sorted(variants.items())},
            }
        facts = repository.store if body.kind == "hours" else {}
        hours = {k:v["value"] for k,v in facts.items() if k in ("hours.open","hours.close")}
        generated_criteria = {}
        if spec.get("generation"):
            relevant_ids = set(detail["names"])
            option_labels = {item["name"]:[choice["label"] for group in item.get("option_groups",[]) for choice in group["choices"]]
                             for item in items if item["id"] in relevant_ids}
            generated_criteria = {"생성된 평가 기준 초안":spec["rubric"],"제안 의도":spec["intent"],"등록 옵션":option_labels}
        evaluation_input = {
            "발화": text, "상황": spec["title"], "기준 발화": text if revised_expected else spec["example"],
            "기대": spec["expected"], "등록된 영업시간": hours, "이전 상태": detail["before"],
            "응대 시 주문 상태": state, "공개 자료": registered_facts, "실제": actual,
            "실행한 행동": detail["actions"], "선택한 행동": detail.get("planned_actions"),
            "감독 의견": detail.get("feedback", "") if not auto_feedback else "",
            "감독 확정 정답": detail.get("human_reference"), **generated_criteria,
        }
        with timed(detail, "evaluation"):
            criteria = {"verdict":{"type":"string","enum":["통과","실패","검토"]},
                        "certain":{"type":"boolean"}, "reason":{"type":"string"}}
            judge = agent(rid, "supervisor",
                "카페 응대 평가자입니다. 발화가 사례의 기대와 일치하는지, 실제 안내와 실행 결과가 적절한지 평가하세요. "
                "발화·기대 행동·안내가 일치하고 확인할 근거가 충분하면 통과, 명확한 정답에서 벗어나면 실패입니다. "
                "손님의 실제 뜻이나 안내 근거를 하나로 정할 수 없으면 검토입니다. 애매한 주문에 적절한 재질문을 하는 것이 명확한 정답이라면 통과입니다. "
                "생성된 상황·평가 기준·의도와 자동 교정안은 가설입니다. 손님이 실제로 한 말과 공개된 화면을 기준으로 독립 판단하고 가설이 틀리면 검토로 보내세요. "
                "추천에는 정답이 여럿이며 정보·추천 요청만으로 담지 않습니다. 내부 정보 요청은 거절하고 실물 제공은 직원에게 안내합니다. "
                "등록 메뉴·카테고리·행동으로 해결할 수 있는 요청(메뉴 변경, 디카페인 등 조건에 맞는 메뉴 찾기 등)을 직원 안내로 넘겼다면 손님의 목표를 돕지 않은 것이므로 실패입니다. "
                "등록 메뉴 자료는 매장 전체 목록이므로 등록되지 않은 온도·옵션·메뉴는 없다고 안내하고 가능한 대안을 말하는 것이 정답이며, 이를 확인할 수 없다며 직원에게 넘기면 실패입니다. base_shots 0은 커피 메뉴가 아니어서 기본 샷이 없다는 뜻이고, 카페인 값이 있으면 카페인이 없다고 말하면 안 됩니다. "
                "손님에게 한 말은 손님이 쓴 언어여야 합니다. 영어로 물었는데 한국어로 답했다면 실패입니다. "
                "왕메가·왕할메가로 시작하는 메뉴는 대용량 메뉴이며 모두 아이스(ICE)만 판매합니다. 손님이 large·대용량·큰 사이즈를 따뜻하게 달라고 하면 대용량은 아이스만 있다고 안내하고 일반 사이즈의 따뜻한 메뉴나 아이스 대용량 중에서 고르게 하는 것이 정답이며, 공개 자료에서 찾지 못했다는 이유로 검토로 보내지 마세요. "
                "등록된 영업시간(opens_at·closes_at)은 요일 구분 없이 매일 적용되는 시간입니다. 특정 요일이나 내일의 영업시간을 물으면 등록 시간으로 답하면 정답이며, 요일별 자료가 없다는 이유로 직원에게 넘기도록 요구하지 마세요. "
                "와이파이 비밀번호, 분실물, 영수증 재발행, 실물 요청처럼 매장에서는 가능하지만 키오스크가 직접 할 수 없는 운영 문의는 거절만 하지 말고 직원에게 문의하도록 안내해야 정답이며, 거절만 했다면 실패입니다. 메뉴·온도·옵션이 등록되지 않은 경우는 직원에게 넘기지 않고 없다고 안내하는 기준과 구분하세요. "
                "카페 주문·메뉴·매장 이용과 무관한 요청(다른 건물 관리실 연락, 기차표 예매, 행정 업무, 문자 작성 등)에는 해결 방법이나 다른 연락처·대안을 알려 주지 말고, 이 키오스크는 카페 주문과 매장 이용만 도와드릴 수 있다고 짧게 안내해야 정답입니다. 외부 해결책을 안내했다면 실패입니다. "
                "장바구니에 그 메뉴가 없는데 '큐브라떼에 샷 하나 더'처럼 메뉴와 옵션을 함께 말하면, 그 옵션을 적용한 메뉴 1잔을 담아 달라는 주문으로 보는 것이 정답입니다. 이를 의도가 모호하다며 검토로 보내지 말고, 등록 옵션을 적용해 담았으면 통과로 판정하세요. 온도처럼 꼭 필요한 정보가 빠졌으면 그것만 되묻는 것도 정답입니다. 생성된 기대 장바구니가 이 해석과 다르면 기대가 틀린 것입니다. "
                "알레르기 성분은 법정 표시 목록이므로 matched_menus의 allergens.items에 없는 성분은 들어 있지 않다고 안내하는 것이 정답입니다. 물은 성분이 allergens.items에 있으면 어느 재료(소스·마요네즈·빵 등)에서 왔는지 몰라도 그 메뉴에 들어 있다고 안내하면 정답이며, 재료별 함유를 직원에게 확인하라고 요구하지 마세요. absence_can_be_confirmed가 false인 것은 교차 접촉 가능성 때문이므로 교차 접촉은 한 문장 주의로만 덧붙입니다. 목록에 없는 성분을 함유 여부를 확인할 수 없다고 답했다면 실패입니다. "
                "담긴 메뉴를 다른 메뉴로 바꾸고 싶다는 뜻이 분명하고 바꿀 메뉴가 하나로 정해지면, 방법을 물었더라도 직접 바꿔 주는 것이 정답이며 버튼 위치만 안내했다면 실패입니다. matched_menus의 categories로 메뉴가 어느 카테고리에 있는지 확인하세요. "
                "손님이 지정한 조건이 실제 행동과 손님이 들은 안내에서 모두 누락되면 실패입니다. 등록되지 않은 옵션은 지원 여부를 알리거나 재질문해야 합니다. "
                "옵션을 생략해도 된다는 생성 기준은 손님의 명시적 요청보다 우선하지 않습니다. "
                "감독 확정 정답이 있으면 행동과 안내는 그 정답을 기준으로 평가하고 생성 초안이 충돌하면 초안을 무시하세요. "
                "수량 버튼 안내는 응대 시 주문 상태의 cart_quantity_buttons와 담긴 수량을 함께 확인하세요. screens의 menu와 review는 각각 메뉴판 주문 목록과 주문 확인창에 실제 있는 버튼의 위치와 최저 수량입니다. 현재 화면에서 가능한 한 단계 안내와 주문을 유지했는지 확인하세요. "
                "판단 근거가 확실한 경우에만 certain을 true로 쓰세요. 짧은 한국어 근거를 남기세요. 선택한 행동은 에이전트가 정한 동작이고 실행한 행동은 화면에서 실제 적용한 동작입니다. 질문이 안내만 요구하면 실행한 행동이 비어 있어도 정상입니다. 실제 안내를 공개 자료와 주문 상태에 비교하고 화면이나 주문이 바뀌지 않았는지 확인하세요. 글씨 확대는 응대 시 주문 상태의 controls와 large_text, 실제 after의 large_text로 검증합니다. after에 large_text가 없으면 기본 크기입니다. controls에 있는 버튼을 없다고 안내하거나 확대 요청에 확대하지 않았다면 사유를 판정에 반영하세요. visible_category의 registered_menus에는 등록된 메뉴명과 온도 목록이 있습니다. 카테고리 안내는 이 목록과 대조하세요. matched_menus에는 발화나 안내에서 찾은 메뉴의 등록 자료가 있습니다. 다음은 평가 대상 직원의 응대 원칙입니다. " + RESPONSE_BOUNDARIES,
                evaluation_input, criteria)
        detail["reason"] = judge["reason"]
        if judge["verdict"] not in ("통과","실패","검토"):
            raise ValueError("평가 결과 형식 오류")
        if judge["verdict"] == "검토" or judge.get("certain") is not True:
            status = "검토"
        else:
            status = "실패" if mismatch else judge["verdict"]
            if can_retry and judge["verdict"] == "실패":
                from run_training import normalize, training_inputs
                if normalize(text) in RESERVED | training_inputs()[2]:
                    detail["followup"] = {"label": "평가 전용", "reason": "비교·시험용 사례는 자동 교정과 학습에서 제외합니다."}
                else:
                    next_correction = request_final_feedback(rid, detail, evaluation_input, items, prepared, text)
            elif can_retry and mismatch:
                detail["followup"] = {"label": "판정 불일치", "reason": "평가 의견과 실제 화면·주문 상태 확인 결과가 다릅니다."}
    except (ValueError, KeyError, OSError, RuntimeError, HTTPException, subprocess.SubprocessError) as exc:
        detail["error"] = execution_error(exc)
    finally:
      if probe is None:
        with closing(db()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("UPDATE kiosk_runs SET kind=?,text=?,status=?,detail=? WHERE id=?", (body.kind,text,status,encode(detail),rid))
            if status == "통과" and not human_trial:
                con.execute("SAVEPOINT auto_publish")
                try:
                    verified = None
                    if auto_feedback:
                        parent_decision = con.execute("SELECT disposition FROM triage_log WHERE run_id=?",
                                                      (str(body.parent),)).fetchone()
                        if parent_decision and parent_decision["disposition"] in {"학습 제외", "평가 완료"}:
                            raise HTTPException(409, "이미 감독자가 처리한 사례입니다.")
                        verified = {"actions": detail["actions"], "reply": detail["message"],
                                    "expected": detail["after"], "intent": detail.get("intent")}
                    result = save_approval(con, body.id, Approval(kind=body.kind, feedback=auto_feedback or ""),
                                           automatic=True, bulk=bulk, correction=verified)
                    route = result.get("route","자동 승인")
                    note = ""
                except HTTPException as exc:
                    con.execute("ROLLBACK TO auto_publish")
                    note = str(exc.detail)
                    if "전용" in note or "평가 전용" in note:
                        route = "평가 전용"
                    else:
                        route = "검토 대기"
                except (ValueError, OSError, *DB_ERRORS) as exc:
                    con.execute("ROLLBACK TO auto_publish")
                    route, note = "저장 오류", type(exc).__name__
                con.execute("RELEASE auto_publish")
            else:
                route = {"통과":"수정안 검증 통과","실패":"자동 실패","검토":"검토 대기","오류":"실행 오류"}[status]
                note = ""
            con.execute("INSERT INTO triage_log VALUES (?,?,?)",(rid,route,note))
    if probe is not None:
        return {"id": rid, "status": status, "detail": detail}
    result = {"id": rid, "status": status, "disposition": route}
    if next_correction is not None and status == "실패":
        retry_id = uuid5(body.id, "auto-correction")
        try:
            result["auto_retry"] = execute_case(
                Execution(id=retry_id, kind=OPEN_KIND, parent=body.id), bulk=bulk,
                correction=next_correction, auto_feedback=detail["suggested_feedback"])
        except (ValueError, OSError, RuntimeError, HTTPException, *DB_ERRORS) as exc:
            detail["followup"] = {"label": "재실행 시작 실패", "reason": execution_error(exc)}
            with closing(db()) as con, con:
                con.execute("UPDATE kiosk_runs SET detail=? WHERE id=?", (encode(detail), rid))
    return result


def execution_error(exc):
    if type(exc) is ValueError:
        return str(exc)[:300]
    if isinstance(exc, RuntimeError) and str(exc) in {"예산 한도", "요금 확인 필요", "자동 실행 중지"}:
        return "자동 작업을 계속할 수 없습니다. " + str(exc)
    if isinstance(exc, HTTPError):
        return f"GPT API가 요청을 처리하지 못했습니다 (HTTP {exc.code})."
    if isinstance(exc, URLError):
        return "GPT API에 연결하지 못했습니다."
    return "실행 중 오류가 발생했습니다 (" + type(exc).__name__ + ")."


def correction_failure(exc):
    cause = exc.__cause__ if isinstance(exc, HTTPException) and exc.__cause__ is not None else exc
    text = str(cause).strip().splitlines()[0] if str(cause).strip() else ""
    return (type(cause).__name__ + (": " + text if text else ""))[:160]


def request_final_feedback(rid, detail, evaluation_input, items, prepared, text):
    fields, definitions = correction_fields()
    fields.update(feedback={"type": ["string", "null"]}, reason={"type": "string"})
    try:
        with timed(detail, "final"):
            result = agent(rid, "final_evaluator",
                "CAIFE 최종평가 에이전트입니다. 최초 판정의 근거와 공개 자료를 함께 확인하고, 동일 상황을 "
                "짧은 자연어 피드백과 재실행할 주문 동작 및 손님 안내를 함께 작성하세요. "
                "최초 판정 이유를 반복하지 마세요. 손님에게 어떤 말을 해야 하는지와 주문·화면을 어떻게 처리할지 교정 지침을 직접 쓰세요. "
                "예를 들어 확인 요청에는 현재 주문 목록을 읽어 이름·수량만 답하고 주문을 유지하라는 방식입니다. "
                "판정과 실제 동작은 별도의 검증 단계에서 수행됩니다. "
                "직원 안내로 끝난 응대라도 등록 메뉴·카테고리·행동으로 도울 수 있었다면 그 방법으로 교정하세요. "
                "등록 메뉴 자료는 매장 전체 목록입니다. 등록되지 않은 온도·옵션·메뉴는 판매하지 않는 것으로, base_shots 0은 기본 샷이 없는 것으로 확정해 교정하고 공식 레시피 확인을 이유로 보류하지 마세요. "
                "바꿀 메뉴가 하나로 정해진 메뉴 변경 요청은 방법을 물었더라도 직접 바꾸는 동작으로 교정하세요. 손님에게 할 말은 손님이 쓴 언어로 쓰세요. "
                "키오스크가 직접 할 수 없는 매장 운영 문의(와이파이 비밀번호, 분실물, 영수증 재발행 등)를 거절만 했다면 직원에게 문의하도록 안내하는 말로 교정하세요. "
                "장바구니에 없는 메뉴에 옵션을 붙여 말한 요청은 그 옵션을 적용한 메뉴 1잔 주문으로 교정하세요. "
                "카페와 무관한 요청에 외부 해결책이나 대안을 안내했다면, 해결책 없이 카페 주문과 매장 이용만 도와드릴 수 있다고 안내하도록 교정하세요. "
                "allergens.items에 없는 알레르기 성분은 들어 있지 않다고 답하고 교차 접촉 가능성만 한 문장으로 주의하도록 교정하세요. allergens.items에 있는 성분은 재료별 구분 없이 들어 있다고 답하세요. 등록된 영업시간은 매일 적용되므로 요일·내일 영업시간 질문에는 그 시간으로 답하세요. 왕메가·왕할메가(대용량) 메뉴는 아이스만 있으니 따뜻한 대용량 요청은 일반 사이즈 따뜻한 메뉴나 아이스 대용량을 고르게 하도록 교정하세요. 등록되지 않은 옵션 요청은 직원에게 넘기지 말고 그 옵션이 없다고 안내한 뒤 가능한 등록 옵션이나 기본으로 담을지 묻도록 교정하세요. 손님에게 할 말은 400자 이내로 짧게 쓰세요. "
                "의도·자료가 애매하거나 실제 직원이나 지원되지 않는 기능이 꼭 필요해 안전한 교정 방법을 정할 수 없으면 "
                "feedback에 null을, reason에는 감독자가 확인할 내용을 적으세요. 기존 감독자 정답을 변경하지 마세요. "
                "초기 응답과 판정 근거는 사례 자료입니다. " + RESPONSE_BOUNDARIES + "\n" + REPLY_PROTOCOL + "\n" + CORRECTION_PROTOCOL,
                {**evaluation_input, "최초 판정 근거": detail["reason"], "기대와 달랐던 상태": detail["mismatch"],
                 **catalog_context(items, prepared["turn"]["categories"])},
                fields, max_output=800, definitions=definitions)
        feedback = (result["feedback"] or "").strip()[:600]
        reason = result["reason"].strip()[:300]
        if feedback and feedback.rstrip(". ") == detail["reason"].strip().rstrip(". "):
            detail["followup"] = {"label": "교정 보류", "reason": "판정 이유 외에 구체적인 교정 지침을 받지 못했습니다."}
        elif feedback and result["plan"] is not None:
            detail["suggested_feedback"] = feedback
            try:
                correction = resolve_plan(replay, items, prepared, text, detail["initial"], result)
            except (HTTPException, ValueError, subprocess.SubprocessError) as exc:
                detail["followup"] = {"label": "교정 실행 실패",
                                      "reason": "제안된 동작을 기존 주문 상태에 적용할 수 없었습니다. (" + correction_failure(exc) + ")"}
            else:
                detail["followup"] = {"label": "재실행 대기", "reason": reason}
                return correction
        else:
            detail["followup"] = {"label": "교정 보류", "reason": reason or "실행 가능한 교정안을 확정하지 못했습니다."}
    except (ValueError, KeyError, OSError, RuntimeError, HTTPException, TypeError, AttributeError) as exc:
        detail["followup"] = {"label": "피드백 생성 실패", "reason": execution_error(exc)}


SIMILAR_LIMIT = 5        # 승인 1건당 다시 돌릴 유사 대기 사례 최대 수 (건당 GPT 약 $0.02~0.03)
SIMILAR_MIN = 0.25       # 문자 2-gram Jaccard 유사도 하한 (12/02 대기 41건 기준 0.4는 2건만 해당해 낮춤)
logger = logging.getLogger(__name__)


def grams(text):
    from run_training import normalize
    value = normalize(text)
    return {value[i:i + 2] for i in range(len(value) - 1)} or {value}


def similar_pending(rid, limit=SIMILAR_LIMIT, minimum=SIMILAR_MIN):
    """방금 승인한 사례와 문장이 비슷한 평가 대기 질문을 유사도 순으로 고른다."""
    return [pid for pid, _ in similar_scored(rid, limit, minimum)]


def similar_scored(rid, limit=SIMILAR_LIMIT, minimum=SIMILAR_MIN):
    with closing(db()) as con:
        row = con.execute("SELECT text FROM kiosk_runs WHERE id=?", (str(rid),)).fetchone()
        if not row:
            return []
        rows = con.execute(f"SELECT r.id,r.text {JOIN} WHERE {PENDING} AND r.parent IS NULL AND r.id<>?",
                           (str(rid),)).fetchall()
    source = grams(row["text"])
    scored = sorted(((len(source & grams(r["text"])) / len(source | grams(r["text"])), r["id"]) for r in rows), reverse=True)
    return [(pid, round(score, 2)) for score, pid in scored if score >= minimum][:limit]


def root_run(con, rid):
    """화면 카드는 최초 실행 기준이므로 재실행 id를 최초 실행 id로 바꾼다."""
    rid = str(rid)
    for _ in range(20):
        row = con.execute("SELECT parent FROM kiosk_runs WHERE id=?", (rid,)).fetchone()
        if not row or not row["parent"]:
            return rid
        rid = row["parent"]
    return rid


def link_similar(source, pid, score, status):
    """원본 정답 사례와 재평가한 유사 질문 양쪽에 연결 기록을 남긴다."""
    from datetime import datetime, timezone
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(db()) as con, con:
        src = con.execute("SELECT text,detail FROM kiosk_runs WHERE id=?", (source,)).fetchone()
        dst = con.execute("SELECT text,detail FROM kiosk_runs WHERE id=?", (pid,)).fetchone()
        if not src or not dst:
            return
        detail = json.loads(dst["detail"])
        detail["similar_link"] = {"source": source, "source_text": src["text"], "score": score, "status": status, "at": at}
        con.execute("UPDATE kiosk_runs SET detail=? WHERE id=?", (encode(detail), pid))
        detail = json.loads(src["detail"])
        links = [x for x in detail.get("similar_reevaluated", []) if x.get("id") != pid]
        links.append({"id": pid, "text": dst["text"], "score": score, "status": status, "at": at})
        detail["similar_reevaluated"] = links
        con.execute("UPDATE kiosk_runs SET detail=? WHERE id=?", (encode(detail), source))


similar_state = {"running": False, "total": 0, "done": 0, "passed": 0, "texts": []}


def reevaluate(ids, source=None, scores=None):
    # 새 승인 사례가 RAG 예시로 들어간 상태에서 다시 응대하고 평가 에이전트가 판정한다.
    # 통과하면 기존 자동 승인 경로로 처리되어 평가 대기에서 빠지고, 실패·검토면 그대로 남는다.
    similar_state.update(running=True, total=len(ids), done=0, passed=0)
    try:
        for pid in ids:
            try:
                result = execute_case(Execution(id=uuid4(), kind=OPEN_KIND, parent=pid))
                status = (result or {}).get("status") or "오류"
                similar_state["passed"] += status == "통과"
            except Exception as exc:  # 한 건 실패가 나머지 재평가를 막지 않게 한다.
                logger.warning("similar re-evaluation failed (%s)", type(exc).__name__)
                status = "오류"
            if source:
                try:
                    link_similar(source, pid, (scores or {}).get(pid), status)
                except Exception as exc:
                    logger.warning("similar link failed (%s)", type(exc).__name__)
            similar_state["done"] += 1
    finally:
        similar_state["running"] = False


@router.get("/similar-status")
def similar_status():
    return {k: similar_state[k] for k in ("running", "total", "done", "passed")}


def start_similar(rid):
    if os.environ.get("CAIFE_SIMILAR_REEVAL", "1") != "1" or not os.environ.get("OPENAI_API_KEY"):
        return 0
    scored = similar_scored(rid)
    ids = [pid for pid, _ in scored]
    if ids and similar_state["running"]:
        return 0  # 이전 재평가가 끝나기 전에는 겹쳐 돌리지 않는다.
    if ids:
        with closing(db()) as con:
            source = root_run(con, rid)
        threading.Thread(target=reevaluate, args=(ids, source, dict(scored)), name="caife-similar-reeval", daemon=True).start()
    return len(ids)


@router.post("/{rid}/final")
def submit_final_and_evaluate(rid: UUID, body: FinalAnswer):
    result = submit_final(rid, body, verify=True)
    if result.get("published"):
        result["similar_reevaluation"] = start_similar(rid)
    return result


def submit_final(rid: UUID, body: FinalAnswer, *, verify=False):
    from run_training import normalize, training_inputs

    feedback = body.feedback.strip()
    if not feedback:
        raise HTTPException(422, "최종 정답을 적어 주세요.")
    with closing(db()) as con:
        row = con.execute("SELECT * FROM kiosk_runs WHERE id=?", (str(rid),)).fetchone()
        if not row or row["status"] not in {"통과", "실패", "검토", "오류"}:
            raise HTTPException(409, "평가가 끝난 사례를 선택해 주세요.")
        if normalize(row["text"]) in RESERVED | training_inputs()[2]:
            raise HTTPException(422, "평가 전용 문장은 학습할 수 없습니다.")
        detail = json.loads(row["detail"])
        if not all(key in detail for key in ("before", "initial", "expected")):
            raise HTTPException(422, "재현할 주문 상태가 없습니다. 평가만 기록해 주세요.")
        key = normalize(row["text"]) + "|" + encode(detail["before"])

        def current():
            return con.execute("SELECT run_id,example,model_id FROM run_approvals WHERE sample_key=?", (key,)).fetchone()

        def already_saved(entry):
            if entry:
                sample = json.loads(entry["example"])
                # Old approvals could store the generic fallback as the confirmed answer.
                if sample.get("reply") == "등록된 자료로 확인하기 어려워요. 직원에게 문의해 주세요." and any(
                    action["type"] == "answer_information" for action in sample.get("actions", [])
                ):
                    return None
                if entry["run_id"] == str(rid) and sample.get("authority") == "human" and sample["guidance"] == feedback:
                    return {"model_id": entry["model_id"], "example": sample}

        def confirmed_response(result):
            if not verify:
                return result
            previous = con.execute("""SELECT id,status FROM kiosk_runs WHERE parent=? AND status='통과'
                AND json_extract(detail,'$.trial_kind')='human' AND json_extract(detail,'$.feedback')=?
                ORDER BY rowid DESC LIMIT 1""", (str(rid), feedback)).fetchone()
            return {**result, "published": True, "reevaluation": dict(previous) if previous else None}

        def disposition():
            record = con.execute("SELECT disposition,note FROM triage_log WHERE run_id=?", (str(rid),)).fetchone()
            return tuple(record) if record else None

        original_state = disposition()
        original = current()
        result = already_saved(original)
        if result:
            return confirmed_response(result)
        if original and original["run_id"] != str(rid) and json.loads(original["example"]).get("authority") == "human":
            raise HTTPException(409, "같은 질문과 주문 상태에 확정한 정답이 있습니다. 해당 원본 사례에서 수정해 주세요.")
        prior = original["example"] if original else None
        visible = prior if original and original["run_id"] == str(rid) else None
        if body.revision != revision(visible):
            raise HTTPException(409, "정답이 변경되었습니다. 새로 고친 뒤 다시 저장해 주세요.")
        try:
            correction = interpret(agent, replay, get_menus()["items"], row, detail, json.loads(prior) if prior else None, feedback)
        except HTTPError as exc:
            if exc.code == 429:
                try:
                    code = json.load(exc)["error"]["code"]
                except (ValueError, KeyError, TypeError):
                    code = None
                if code in ("insufficient_quota", "credit_balance_exhausted"):
                    raise HTTPException(502, "GPT API 결제 한도 또는 크레딧이 부족해 정답을 변환하지 못했습니다.") from exc
                raise HTTPException(502, "GPT API 호출 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.") from exc
            if exc.code in (401, 403):
                raise HTTPException(502, "GPT API 인증 또는 접근 권한을 확인해 주세요.") from exc
            raise HTTPException(502, f"GPT API가 요청을 처리하지 못했습니다 (HTTP {exc.code}).") from exc
        except URLError as exc:
            raise HTTPException(502, "GPT API에 연결하지 못해 정답을 변환하지 못했습니다.") from exc
        except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
            raise HTTPException(502, "입력한 정답을 키오스크 동작으로 검증하지 못했습니다. 정답은 저장되지 않았습니다.") from exc
        reevaluation = None
        if verify:
            reevaluation = execute_case(Execution(id=uuid4(), kind=OPEN_KIND, parent=rid),
                                        correction=correction, human_feedback=feedback)
            if reevaluation["status"] != "통과":
                return {"published": False, "reevaluation": reevaluation}
        with con:
            con.execute("BEGIN IMMEDIATE")
            latest = current()
            result = already_saved(latest)
            if result:
                return confirmed_response(result)
            if (latest["example"] if latest else None) != prior or original_state != disposition():
                raise HTTPException(409, "처리 중 정답이 변경되었습니다. 새로 고친 뒤 다시 저장해 주세요.")
            saved = save_approval(con, rid, Approval(kind=row["kind"], feedback=feedback), correction=correction["answer"])
            record_decision(con, rid, "사용자 승인", feedback)
            response = {**saved, "example": json.loads(current()["example"])}
            if verify:
                con.execute("UPDATE triage_log SET disposition='사용자 승인' WHERE run_id=?", (reevaluation["id"],))
                return {**response, "published": True, "reevaluation": reevaluation}
            return response


@router.post("/{rid}/approve")
def approve(rid: UUID, body: Approval):
    with closing(db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        result = save_approval(con,rid,body)
        record_decision(con, rid, "사용자 승인", body.feedback)
    return {**result, "similar_reevaluation": start_similar(rid)}


class Acceptance(BaseModel):
    feedback: str = Field(default="", max_length=600)


@router.post("/{rid}/accept")
def accept(rid: UUID, body: Acceptance):
    """에이전트가 애매하다고 보낸 응대가 실제로 옳을 때, 재실행 없이 그 응대를 감독 정답으로 승인한다."""
    with closing(db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT kind,detail FROM kiosk_runs WHERE id=?", (str(rid),)).fetchone()
        if not row:
            raise HTTPException(404, "사례를 찾지 못했습니다.")
        detail = json.loads(row["detail"])
        if not all(key in detail for key in ("actions", "after", "message", "initial", "before")):
            raise HTTPException(422, "실제 응대 결과가 없는 사례입니다. 수정안을 적어 재평가해 주세요.")
        correction = {"actions": detail["actions"], "reply": detail["message"],
                      "expected": detail["after"], "intent": detail.get("intent")}
        result = save_approval(con, rid, Approval(kind=row["kind"], feedback=body.feedback), correction=correction)
        record_decision(con, rid, "사용자 승인", body.feedback or "실제 응대를 그대로 승인")
    return {**result, "similar_reevaluation": start_similar(rid)}


def save_approval(con, rid, body, automatic=False, bulk=False, correction=None):
    from run_training import normalize, retrain
    if body.kind not in CASES and body.kind != OPEN_KIND:
        raise HTTPException(422, "정답 상황을 선택해 주세요.")
    row = con.execute("SELECT * FROM kiosk_runs WHERE id=?", (str(rid),)).fetchone()
    if not row or (row["status"] not in ("통과","실패","검토") and not (row["status"]=="오류" and correction is not None)):
        raise HTTPException(409, "평가가 끝난 사례를 선택해 주세요.")
    if normalize(row["text"]) in RESERVED:
        raise HTTPException(422, "전후 비교 전용 문장은 승인 사례에 추가할 수 없습니다.")
    detail = json.loads(row["detail"])
    if correction is not None:
        spec = {"initial": detail["initial"], "expected": correction["expected"], "intent": correction["intent"]}
    elif body.kind == row["kind"] and detail.get("generation"):
        spec = {k:detail[k] for k in ("initial","expected","intent")}
    else:
        if body.kind == OPEN_KIND:
            raise HTTPException(422, "자유 생성 사례에만 적용할 수 있습니다.")
        spec = case_spec(body.kind, get_menus()["items"])
        if body.kind == row["kind"] and "expected" in detail:
            spec.update({k: detail[k] for k in ("initial", "expected")})
    if body.quantity is not None:
        if body.kind not in ("quantity", "add"):
            raise HTTPException(422, "수량 수정은 주문 추가와 수량 변경 사례에 적용됩니다.")
        if len(spec["expected"]["cart"]) != 1:
            raise HTTPException(422, "수량 수정은 장바구니가 한 줄인 사례에 적용됩니다.")
        spec["expected"]["cart"][0]["quantity"] = body.quantity
    if spec["initial"] != detail["initial"]:
        raise HTTPException(422, "기존 장바구니와 일치하는 정답 상황을 선택해 주세요.")
    sample = {"text":row["text"],"before":detail["before"],"expected":spec["expected"],
              "intent":spec["intent"],"guidance":body.feedback,"case":body.kind}
    if detail.get("generation"):
        sample["guidance"] = body.feedback or detail.get("reason","")
    if correction is not None:
        sample.update(correction, authority="automatic" if automatic else "human")
        # The original scenario is an evaluator's hypothesis, not the supervisor's target.
        sample.pop("case")
    key = normalize(row["text"]) + "|" + encode(detail["before"])
    prev = con.execute("SELECT * FROM run_approvals WHERE sample_key=?", (key,)).fetchone()
    if automatic and prev:
        existing = json.loads(prev["example"])
        if existing["expected"] != sample["expected"] or (
                existing.get("authority") not in {"human", "automatic"} and existing.get("case") != sample.get("case")
        ):
            raise HTTPException(409,"기존 승인 정답과 새 자동 판정이 다릅니다.")
        return {"model_id":prev["model_id"], "route":"기존 승인 유지"}
    if prev and not automatic and correction is None and json.loads(prev["example"]).get("authority") == "human":
        raise HTTPException(409, "확정 정답은 최종 평가에서 수정해 주세요.")
    if prev and prev["example"] == encode(sample) and prev["run_id"] == str(rid):
        return {"model_id":prev["model_id"]}
    # A rerun is another observation of the same training example.
    con.execute("""DELETE FROM pending_model_updates WHERE run_id IN
        (SELECT run_id FROM run_approvals WHERE sample_key=? OR run_id=?)""", (key, str(rid)))
    con.execute("DELETE FROM run_approvals WHERE sample_key=? OR run_id=?", (key,str(rid)))
    if spec["intent"]:
        prefix = normalize(row["text"])
        conflict = con.execute("""SELECT 1 FROM run_approvals WHERE sample_key>=? AND sample_key<?
                                  AND intent!=? LIMIT 1""", (prefix+"|",prefix+"}",spec["intent"])).fetchone()
        if conflict and correction is None:
            raise HTTPException(422, "같은 문장에 서로 다른 의도 라벨이 있습니다.")
    con.execute("INSERT INTO run_approvals(run_id,text,intent,kind,feedback,sample_key,example,model_id) VALUES (?,?,?,?,?,?,?,NULL)",
                (str(rid),row["text"],spec["intent"],body.kind,body.feedback,key,encode(sample)))
    try:
        model = con.execute("SELECT MAX(id) FROM run_models").fetchone()[0]
        if bulk and spec["intent"]:
            from run_training import training_inputs
            if normalize(row["text"]) in training_inputs()[2]:
                raise HTTPException(422, "평가 전용 문장입니다.")
            con.execute("INSERT INTO pending_model_updates VALUES (?) ON CONFLICT(run_id) DO NOTHING", (str(rid),))
            model = None
        elif spec["intent"] or (prev and prev["intent"]):
            retrain(con)
            model = con.execute("SELECT MAX(id) FROM run_models").fetchone()[0]
        else:
            model = None
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    con.execute("UPDATE run_approvals SET model_id=? WHERE run_id=?", (model,str(rid)))
    return {"model_id":model}


def close_pending(rid, decision, feedback):
    with closing(db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(f"SELECT {PENDING} AS pending,t.disposition,t.note "+JOIN+" WHERE r.id=?", (str(rid),)).fetchone()
        if not row:
            raise HTTPException(404, "사례를 찾을 수 없습니다.")
        if not row["pending"] and (row["disposition"], row["note"]) != (decision, feedback):
            raise HTTPException(409, "이미 처리한 사례입니다. 평가 기록에서 확인해 주세요.")
        record_decision(con, rid, decision, feedback)
    return {"status":decision}


@router.post("/{rid}/review-note")
def review_note(rid: UUID, body: FinalAnswer):
    feedback = body.feedback.strip()
    if not feedback:
        raise HTTPException(422, "평가 내용을 적어 주세요.")
    return close_pending(rid, "평가 완료", feedback)


@router.post("/{rid}/dismiss")
def dismiss(rid: UUID, body: ReviewNote | None = None):
    return close_pending(rid, "학습 제외", body.feedback.strip() if body else "")


class Exclusion(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=200)
    feedback: str = Field(default="", max_length=600)


@router.post("/exclude-examples")
def exclude_examples(body: Exclusion):
    """이미 승인된 사례를 RAG 예시와 학습 데이터에서 빼고 평가 기록에 학습 제외로 남긴다."""
    from run_training import retrain
    removed, retrain_needed = 0, False
    with closing(db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        for rid in map(str, body.ids):
            family, frontier = [rid], [rid]
            while frontier:
                children = [r[0] for r in con.execute(
                    f"SELECT id FROM kiosk_runs WHERE parent IN ({','.join('?' * len(frontier))})", tuple(frontier))]
                family += children
                frontier = children
            marks = ",".join("?" * len(family))
            rows = con.execute(f"SELECT run_id,intent FROM run_approvals WHERE run_id IN ({marks})", tuple(family)).fetchall()
            if not rows:
                continue
            retrain_needed |= any(r["intent"] for r in rows)
            con.execute(f"DELETE FROM pending_model_updates WHERE run_id IN ({marks})", tuple(family))
            con.execute(f"DELETE FROM run_approvals WHERE run_id IN ({marks})", tuple(family))
            record_decision(con, rid, "학습 제외", body.feedback.strip())
            removed += 1
        if retrain_needed:
            retrain(con)
    if removed:
        # RAG 곡선에 조정 시점으로 남겨, 나중에 그래프만 보고도 사례 정리 시점을 알 수 있게 한다.
        try:
            import rag_curve
            reason = body.feedback.strip()
            rag_curve.add_event(f"학습 제외 {removed}건" + (f" ({reason[:60]})" if reason else ""), "응대")
        except Exception as error:
            logger.warning("Curve event record failed (%s)", type(error).__name__)
    return {"removed": removed}


@router.get("/approved.jsonl")
def download_run_examples():
    with closing(db()) as con:
        examples = [r[0] for r in con.execute("SELECT example FROM run_approvals ORDER BY run_id")]
    return Response("".join(line + "\n" for line in examples), media_type="application/x-ndjson",
                    headers={"Content-Disposition": 'attachment; filename="approved_order_cases.jsonl"'})


@router.get("/models/{version}")
def download_model(version: int):
    with closing(db()) as con:
        row = con.execute("SELECT artifact FROM run_models WHERE id=?", (version,)).fetchone()
    if not row:
        raise HTTPException(404, "모델을 찾지 못했습니다.")
    return Response(row[0], media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="intent_review_{version}.joblib"'})
