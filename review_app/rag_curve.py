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
        rows = con.execute("SELECT report FROM paired_evaluations WHERE id LIKE 'curve:%' AND id<>?", (RETRIEVAL_ID,)).fetchall()
    reports = [json.loads(r[0]) for r in rows]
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
    mode: str = "now"  # now: 현재 전체 사례로 1점, backfill: 0부터 100건 간격으로 과거 곡선 재현


@router.get("")
def curve():
    total = len(examples())
    return {"step": STEP, "approved": total, "next": (total // STEP + 1) * STEP, "running": state["running"],
            "error": state["error"], "points": points(), "cases": len(CASES)}


def batches(size=STEP):
    """자동·수동으로 처음 평가한 질문을 순서대로 size건씩 묶어 첫 판정 통과율과 기대 상태 일치율을 계산한다.
    재시도(교정 재실행)는 제외한다. 묶음이 뒤로 갈수록 더 많은 승인 사례를 참고한 상태에서 처리된 질문이다."""
    with closing(review.db()) as con:
        rows = con.execute("""SELECT status, json_extract(detail,'$.mismatch') AS mismatch,
            json_extract(detail,'$.timings_ms.action') AS action_ms FROM kiosk_runs
            WHERE parent IS NULL AND json_extract(detail,'$.trial_kind') IS NULL
            AND status IN ('통과','실패','검토','오류') ORDER BY rowid""").fetchall()
    result = []
    for start in range(0, len(rows) - size + 1, size):
        chunk = rows[start:start + size]
        matched = sum(r["status"] != "오류" and (r["mismatch"] in (None, "", "[]")) for r in chunk)
        times = sorted(r["action_ms"] for r in chunk if isinstance(r["action_ms"], (int, float)))
        result.append({"end": start + size, "passed": sum(r["status"] == "통과" for r in chunk) / size,
                       "state_match": matched / size, "errors": sum(r["status"] == "오류" for r in chunk),
                       "median_ms": times[len(times) // 2] if times else None,
                       "p95_ms": times[min(len(times) - 1, int(len(times) * 0.95))] if times else None})
    return {"size": size, "total": len(rows), "batches": result}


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
