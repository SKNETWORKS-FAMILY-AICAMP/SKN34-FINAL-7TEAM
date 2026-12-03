"""승인 사례 100건마다 같은 고정 발화로 평가를 실행해 RAG 성장 곡선을 쌓는다.

곡선 점은 기존 paired_evaluations 테이블에 id `curve:<승인 건수>`로 저장하여 스키마를 바꾸지 않는다.
검색 품질(Hit@3·MRR)은 GPT 없이 색인 서비스가 계산하고, 정확도·속도는 고정 발화 7개를 GPT로 실행해 잰다.
"""
import json
import logging
import os
import random
import threading
from contextlib import closing
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import comparisons
import run_review as review
from backend.app.review_feedback import normalized, read_approved
from backend.app.vector_client import request_json
from holdout import CASES, RESERVED

STEP = 100
CHECK_SECONDS = 60
router = APIRouter(prefix="/api/curve")
lock = threading.Lock()
logger = logging.getLogger(__name__)
state = {"running": None, "error": ""}


def examples():
    return [r for r in read_approved() if normalized(r["text"]) not in RESERVED]


def points():
    with closing(review.db()) as con:
        # PostgreSQL 드라이버는 파라미터와 함께 쓴 LIKE의 %를 자리표시자로 읽으므로 캐시 행은 파이썬에서 거른다.
        rows = con.execute("SELECT id,report FROM paired_evaluations WHERE id LIKE 'curve:%'").fetchall()
    reports = [json.loads(r[1]) for r in rows if r[0] not in (RETRIEVAL_ID, EVENTS_ID) and not r[0].startswith("curve:test")]
    return sorted(reports, key=lambda r: (r["approved"], r.get("kind") != "auto"))


RETRIEVAL_ID = "curve:retrieval"  # 검색 품질 계산 결과 캐시 (paired_evaluations 재사용, 비교 목록에서는 curve:%로 제외됨)


def cached_retrieval():
    with closing(review.db()) as con:
        row = con.execute("SELECT report FROM paired_evaluations WHERE id=?", (RETRIEVAL_ID,)).fetchone()
    return json.loads(row[0]) if row else None


def store_retrieval(result):
    from datetime import datetime, timezone
    result = {**result, "approved_at_compute": len(examples()), "computed_at": datetime.now(timezone.utc).isoformat()}
    with closing(review.db()) as con, con:
        con.execute("INSERT INTO paired_evaluations(id,report) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET report=excluded.report",
                    (RETRIEVAL_ID, review.encode(result)))
    return result


def retrieval():
    url = os.environ.get("CAIFE_VECTOR_SEARCH_URL", "").rstrip("/")
    if not url:
        return None
    try:
        return request_json(url + "/evaluate", body={"sizes": "every100", "seeds": 3}, timeout=300)
    except (OSError, ValueError, KeyError) as error:
        logger.warning("Retrieval curve failed (%s)", type(error).__name__)
        return None


def run_point(size, kind, pool):
    """pool의 앞 size건만 참고 사례로 넣고 고정 발화 7개를 실행한다."""
    pid = f"curve:{size}"
    subset = pool[:size]
    report = {"id": pid, "kind": kind, "approved": size, "status": "진행 중",
              "model": review.review_model("action_generator"), "results": [], "summary": {}}
    with closing(review.db()) as con, con:
        con.execute("INSERT INTO paired_evaluations(id,report) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET report=excluded.report",
                    (pid, review.encode(report)))
    items = review.get_menus()["items"]
    for key in CASES:
        metering = str(uuid5(NAMESPACE_URL, f"caife:curve:{size}:{kind}:{key}"))
        report["results"].append({"key": key, "title": CASES[key][0], "run": comparisons.evaluate(metering, key, items, subset)})
    report["summary"] = comparisons.summarize([{"run": r["run"]} for r in report["results"]], "run")
    report["status"] = "완료"
    with closing(review.db()) as con, con:
        con.execute("UPDATE paired_evaluations SET report=? WHERE id=?", (review.encode(report), pid))


def run_job(sizes, kind):
    try:
        pool = examples()
        if kind == "backfill":
            random.Random(0).shuffle(pool)  # 전후 비교 곡선과 같은 순서로 누적을 재현한다.
        done = {p["approved"] for p in points() if p["status"] == "완료"}
        for size in sizes:
            if size in done and kind != "manual":
                continue
            state["running"] = f"사례 {size}건 평가 중"
            run_point(min(size, len(pool)), kind, pool)
        state["error"] = ""
    except Exception as error:  # 백그라운드 작업이 멈춘 이유만 화면에 남긴다.
        logger.exception("RAG curve job failed")
        state["error"] = "평가 중단 · " + type(error).__name__
    finally:
        state["running"] = None
        lock.release()


def start(sizes, kind):
    if not lock.acquire(blocking=False):
        return False
    threading.Thread(target=run_job, args=(sizes, kind), name="caife-rag-curve", daemon=True).start()
    return True


def due():
    """새로 넘긴 100건 단위 중 아직 기록이 없는 마지막 단위를 돌려준다."""
    milestone = len(examples()) // STEP * STEP
    if milestone < STEP or not os.environ.get("OPENAI_API_KEY"):
        return None
    recorded = {p["approved"] // STEP * STEP for p in points()}
    return milestone if milestone not in recorded else None


AUTO_FIXED = os.environ.get("CAIFE_CURVE_FIXED_AUTO") == "1"  # 고정 7문항 자동 평가는 기본 끔 (랜덤 생성 묶음 곡선으로 대체)


def watch(stop):
    while AUTO_FIXED and not stop.wait(CHECK_SECONDS):
        try:
            milestone = due()
            if milestone:
                start([milestone], "auto")
        except Exception as error:
            logger.warning("RAG curve check failed (%s)", type(error).__name__)


def initialize():
    stop = threading.Event()
    threading.Thread(target=watch, args=(stop,), name="caife-rag-curve-watch", daemon=True).start()
    return stop


class Run(BaseModel):
    mode: str = "now"  # now: 현재 사례 수로 고정 7문항 1점, backfill: 0부터 100건 간격 재현


# ── 저장 도우미 (paired_evaluations 재사용) ──
def stored(pid):
    with closing(review.db()) as con:
        row = con.execute("SELECT report FROM paired_evaluations WHERE id=?", (pid,)).fetchone()
    return json.loads(row[0]) if row else None


def save(pid, report):
    with closing(review.db()) as con, con:
        con.execute("INSERT INTO paired_evaluations(id,report) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET report=excluded.report",
                    (pid, review.encode(report)))



@router.get("")
def curve():
    total = len(examples())
    return {"step": STEP, "approved": total, "next": (total // STEP + 1) * STEP, "running": state["running"],
            "error": state["error"], "points": points(), "cases": len(CASES)}


# 실험 조건을 바꾼 시점. at은 처음 평가한 질문의 순번(이 번호부터 적용), kind는
# '시험'(문제 구성 변경)과 '응대'(행동·평가 기준 수정, RAG 사례 정리)로 나눈다.
# 기록은 DB(paired_evaluations id=curve:events)에 저장하며, 처음에는 2026-12-03 실행 로그로 채운다.
# 이후 조정은 화면의 '조정 기록 추가'나 학습 제외 API가 자동으로 덧붙인다.
EVENTS_ID = "curve:events"
DEFAULT_EVENTS = [
    {"at": 852, "kind": "시험", "label": "9유형 균형 생성 시작 (외국어 손님·범위 밖 각 1/9 고정 투입)"},
    {"at": 959, "kind": "시험", "label": "외국어 손님 질문을 영어로 한정"},
    {"at": 1001, "kind": "응대", "label": "손님 언어로 응답하도록 수정 · 범위 밖 외부 해결책 사례 41건 학습 제외"},
    {"at": 1101, "kind": "응대", "label": "알레르기 '목록에 없으면 없다' 응답 수정 · '확인 불가' 사례 8건 학습 제외"},
    {"at": 1201, "kind": "응대", "label": "미등록 옵션·범위 밖 응답 수정 · 영업시간 매일 적용 기준 · 직원 안내 사례 40건 학습 제외"},
    {"at": 1301, "kind": "응대", "label": "왕메가(대용량) 아이스 전용 평가 기준 추가"},
]
EVENT_KINDS = ("시험", "응대")
FIRST_EVALUATIONS = """FROM kiosk_runs WHERE parent IS NULL AND json_extract(detail,'$.trial_kind') IS NULL
            AND status IN ('통과','실패','검토','오류')"""
events_lock = threading.Lock()


def first_evaluations():
    with closing(review.db()) as con:
        return con.execute("SELECT COUNT(*) " + FIRST_EVALUATIONS).fetchone()[0]


def events():
    current = stored(EVENTS_ID)
    items = current["items"] if current else DEFAULT_EVENTS
    return sorted(items, key=lambda e: e["at"])


def add_event(label, kind="응대", at=None):
    """조정 기록을 추가한다. at을 생략하면 다음에 처음 평가될 질문 번호부터 적용된 것으로 본다.
    같은 번호·같은 종류의 기록이 이미 있으면 설명을 이어 붙여 점선 하나로 보이게 한다."""
    label = " ".join(str(label).split())[:200]
    if not label or kind not in EVENT_KINDS:
        raise ValueError("조정 내용과 종류(시험·응대)를 확인해 주세요.")
    with events_lock:
        at = int(at) if at else first_evaluations() + 1
        items = [dict(e) for e in events()]
        same = next((e for e in items if e["at"] == at and e["kind"] == kind), None)
        if same:
            if label not in same["label"]:
                same["label"] = same["label"] + " · " + label
        else:
            items.append({"at": at, "kind": kind, "label": label})
        save(EVENTS_ID, {"id": EVENTS_ID, "items": sorted(items, key=lambda e: e["at"])})
    return events()


def remove_event(index):
    with events_lock:
        items = events()
        if not 0 <= index < len(items):
            raise ValueError("없는 조정 기록입니다.")
        del items[index]
        save(EVENTS_ID, {"id": EVENTS_ID, "items": items})
    return events()


class Event(BaseModel):
    label: str = ""
    kind: str = "응대"
    at: int | None = None


@router.get("/events")
def list_events():
    return {"events": events(), "next": first_evaluations() + 1}


@router.post("/events")
def create_event(body: Event):
    try:
        return {"events": add_event(body.label, body.kind, body.at)}
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.delete("/events/{index}")
def delete_event(index: int):
    try:
        return {"events": remove_event(index)}
    except ValueError as error:
        raise HTTPException(404, str(error)) from None


def batches(size=STEP):
    """자동·수동으로 처음 평가한 질문을 순서대로 size건씩 묶어 첫 판정 통과율과 기대 상태 일치율을 계산한다.
    재시도(교정 재실행)는 제외한다. 묶음이 뒤로 갈수록 더 많은 승인 사례를 참고한 상태에서 처리된 질문이다."""
    with closing(review.db()) as con:
        rows = con.execute("""SELECT status, json_extract(detail,'$.mismatch') AS mismatch,
            json_extract(detail,'$.timings_ms.action') AS action_ms,
            json_extract(detail,'$.generation.topic') AS topic """ + FIRST_EVALUATIONS + " ORDER BY rowid").fetchall()
    result = []
    for start in range(0, len(rows) - size + 1, size):
        chunk = rows[start:start + size]
        matched = sum(r["status"] != "오류" and (r["mismatch"] in (None, "", "[]")) for r in chunk)
        times = sorted(float(r["action_ms"]) for r in chunk if str(r["action_ms"] or "").replace(".", "", 1).isdigit())
        result.append({"end": start + size, "passed": sum(r["status"] == "통과" for r in chunk) / size,
                       "state_match": matched / size, "errors": sum(r["status"] == "오류" for r in chunk),
                       "median_ms": times[len(times) // 2] if times else None,
                       "p25_ms": times[len(times) // 4] if times else None,
                       "p75_ms": times[min(len(times) - 1, len(times) * 3 // 4)] if times else None,
                       "count": len(times),
                       "p95_ms": times[min(len(times) - 1, int(len(times) * 0.95))] if times else None})
    topics = {}
    for start in range(0, len(rows), size):
        for r in rows[start:start + size]:
            if r["topic"]:
                cell = topics.setdefault(r["topic"], {}).setdefault(start + size, [0, 0])
                cell[0] += r["status"] == "통과"
                cell[1] += 1
    by_topic = {name: [{"end": end, "passed": hit / count, "count": count} for end, (hit, count) in sorted(cells.items())]
                for name, cells in sorted(topics.items())}
    shown = [e for e in events() if e["at"] <= len(rows)]
    return {"size": size, "total": len(rows), "batches": result, "topics": by_topic, "events": shown}


@router.get("/batches")
def batch_curve():
    return batches()


@router.get("/retrieval")
def retrieval_curve():
    # 저장된 결과를 바로 돌려준다. 처음 한 번만 계산해 저장한다.
    cached = cached_retrieval()
    if cached is not None:
        return cached
    return recompute_retrieval()


@router.post("/retrieval")
def recompute_retrieval():
    result = retrieval()
    if result is None:
        raise HTTPException(503, "검색 색인 서비스에 연결하지 못했습니다.")
    return store_retrieval(result)


@router.post("")
def run(body: Run):
    total = len(examples())
    if not total:
        raise HTTPException(409, "주문 사례를 먼저 한 건 승인해 주세요.")
    if body.mode == "backfill":
        sizes, kind = [*range(0, total, STEP), total], "backfill"
    elif body.mode == "now":
        sizes, kind = [total], "manual"
    else:
        raise HTTPException(422, "실행 방식을 선택해 주세요.")
    if not start(sizes, kind):
        raise HTTPException(409, "RAG 곡선 평가가 이미 실행 중입니다.")
    return {"planned": len(sizes) * len(CASES)}
