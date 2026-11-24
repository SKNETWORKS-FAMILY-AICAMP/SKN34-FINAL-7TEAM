"""Run a finite, budgeted review campaign in the local CAIFE Review service."""
import hashlib
import json
import os
import threading
from contextlib import closing
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import run_review as review
from batch_meter import billed_job, review_model
from run_cases import CASES, varied_case
from run_training import normalize, retrain, training_inputs

router = APIRouter(prefix="/api/automatic")
SCHEMA = """
CREATE TABLE IF NOT EXISTS auto_jobs(
 id TEXT PRIMARY KEY, target INTEGER NOT NULL, budget INTEGER NOT NULL, state TEXT NOT NULL,
 spent INTEGER DEFAULT 0, reserved INTEGER DEFAULT 0, serial INTEGER DEFAULT 0,
 evaluated INTEGER DEFAULT 0, duplicates INTEGER DEFAULT 0, streak INTEGER DEFAULT 0,
 queued TEXT DEFAULT '[]', current_run TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS auto_one_active ON auto_jobs(state) WHERE state='실행 중';
CREATE TABLE IF NOT EXISTS auto_samples(
 fingerprint TEXT PRIMARY KEY, run_id TEXT UNIQUE NOT NULL, job_id TEXT NOT NULL);
"""
worker_lock = threading.Lock()


class Job(BaseModel):
    target: int = Field(ge=1, le=100000)
    budget_cents: int = Field(ge=1, le=5000)


def initialize():
    with closing(review.db()) as con, con:
        con.executescript(SCHEMA)
        # The shipped review container has a single worker. Unreceipted calls must
        # never be silently replayed or released after a process interruption.
        con.execute("""UPDATE auto_jobs SET state='중단 기록 확인',current_run=NULL WHERE
                       (state='실행 중' AND current_run IS NOT NULL) OR reserved>0""")


@router.get("")
def latest():
    with closing(review.db()) as con:
        row = con.execute("""SELECT id,target,budget,state,spent,reserved,evaluated,duplicates,serial,current_run
                            FROM auto_jobs ORDER BY rowid DESC LIMIT 1""").fetchone()
    return {"job": dict(row) if row else None, "models": {role:review_model(role)
            for role in ("question_generator","action_generator","supervisor")}}


@router.post("")
def start(settings: Job):
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        raise HTTPException(422, "리뷰 서비스에 API 키를 설정해 주세요.")
    with closing(review.db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM auto_jobs WHERE state='실행 중' OR reserved>0").fetchone():
            raise HTTPException(409, "진행 중인 작업 또는 요금 확인이 필요한 호출이 있습니다.")
        con.execute("INSERT INTO auto_jobs(id,target,budget,state) VALUES (?,?,?,'실행 중')",
                    (str(uuid4()),settings.target,settings.budget_cents * 10_000_000))
    wake()
    return latest()


@router.post("/{jid}/stop")
def stop(jid: str):
    with closing(review.db()) as con, con:
        con.execute("UPDATE auto_jobs SET state='사용자 중지' WHERE id=? AND state='실행 중'", (jid,))
    return latest()


@router.post("/{jid}/settle")
def settle_unknown(jid: str):
    with closing(review.db()) as con, con:
        changed = con.execute("""UPDATE auto_jobs SET spent=spent+reserved,reserved=0,state='최대 예상액 정산'
            WHERE id=? AND reserved>0 AND state IN ('요금 확인 필요','중단 기록 확인','실행 오류')
            AND current_run IS NULL""", (jid,))
        if not changed.rowcount:
            raise HTTPException(409, "정산할 미확인 호출이 없습니다.")
    return latest()


def generate_pack(row, items):
    size = min(8, row["target"] - row["evaluated"])
    serial = row["serial"]
    seed = int(row["id"][:8], 16)
    styles = ("짧은 일상 대화", "앞말을 고쳐 말함", "자연스러운 지역 어투", "정중한 부탁",
              "키오스크가 낯선 손님", "간접 표현", "주문을 서두르는 손님")
    entries = []
    for i in range(size):
        n = serial + i
        kind = tuple(CASES)[(seed+n) % len(CASES)]
        spec = varied_case(kind, items, seed+n)
        entries.append({"번호": i, "상황": kind, "예시": spec["example"],
                        "말투": styles[(seed+n+n//len(CASES)) % len(styles)]})
    result = review.agent(row["id"], "question_generator",
        "각 번호의 손님 발화를 한 문장씩 작성하세요. 기준 메뉴·수량·온도·요청은 유지하고 "
        "각 말투와 대화 맥락에 맞게 자연스럽게 바꾸세요. 고령층 말투를 희화화하지 마세요. "
        "입력 순서대로 text 배열만 반환하세요.", entries,
        {"text":{"type":"array","items":{"type":"string"}}}, max_output=160*size)
    texts = result.get("text")
    if not isinstance(texts,list) or len(texts)!=size or any(not isinstance(t,str) or not 0<len(t.strip())<=500 for t in texts):
        raise ValueError("질문 묶음 형식 오류")
    return [{"kind":e["상황"],"text":t.strip(),"seed":seed+serial+i} for i,(e,t) in enumerate(zip(entries,texts))]


def train_pending(minimum):
    with closing(review.db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        count = con.execute("SELECT COUNT(*) FROM pending_model_updates").fetchone()[0]
        if count < minimum:
            return
        retrain(con)
        con.execute("""UPDATE run_approvals SET model_id=(SELECT MAX(id) FROM run_models)
                       WHERE run_id IN (SELECT run_id FROM pending_model_updates)""")
        con.execute("DELETE FROM pending_model_updates")


def process(row, items):
    jid = row["id"]
    queue = json.loads(row["queued"])
    if not queue:
        queue = generate_pack(row, items)
        with closing(review.db()) as con, con:
            con.execute("UPDATE auto_jobs SET queued=?,serial=serial+? WHERE id=?",
                        (review.encode(queue),len(queue),jid))
    entry = queue.pop(0)
    spec = varied_case(entry["kind"], items, entry["seed"])
    text = entry["text"]
    key = normalize(text)
    rid = uuid4()
    fingerprint = hashlib.sha256(review.encode([key,spec["initial"]]).encode()).hexdigest()
    with closing(review.db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT state FROM auto_jobs WHERE id=?", (jid,)).fetchone()[0] != "실행 중":
            return
        con.execute("UPDATE auto_jobs SET queued=? WHERE id=?", (review.encode(queue),jid))
        protected = key in review.RESERVED or key in training_inputs()[2]
        if protected or not con.execute("INSERT OR IGNORE INTO auto_samples VALUES (?,?,?)",
                                        (fingerprint,str(rid),jid)).rowcount:
            con.execute("""UPDATE auto_jobs SET duplicates=duplicates+1,streak=streak+1,
                         state=CASE WHEN streak>=31 THEN '중복 반복' ELSE state END WHERE id=?""", (jid,))
            return
        con.execute("UPDATE auto_jobs SET current_run=? WHERE id=?", (str(rid),jid))
    review.execute_case(review.Execution(id=rid,kind=entry["kind"],text=text), spec_override=spec, bulk=True)
    with closing(review.db()) as con, con:
        status = con.execute("SELECT status FROM kiosk_runs WHERE id=?", (str(rid),)).fetchone()[0]
        if status == "오류":
            con.execute("UPDATE auto_jobs SET state=CASE WHEN state='실행 중' THEN '실행 오류' ELSE state END WHERE id=?", (jid,))
        else:
            con.execute("""UPDATE auto_jobs SET evaluated=evaluated+1,streak=0,
                state=CASE WHEN state='실행 중' AND evaluated+1>=target THEN '완료' ELSE state END WHERE id=?""", (jid,))
        con.execute("""UPDATE auto_jobs SET current_run=NULL,
                    state=CASE WHEN reserved>0 THEN '요금 확인 필요' ELSE state END WHERE id=?""", (jid,))
    train_pending(100)


def run():
    with worker_lock:
        while True:
            with closing(review.db()) as con:
                row = con.execute("SELECT * FROM auto_jobs WHERE state='실행 중'").fetchone()
            if row is None:
                train_pending(1)
                return
            try:
                with billed_job(row["id"]):
                    process(row, review.get_menus()["items"])
            except Exception:
                import logging
                logging.getLogger(__name__).exception("자동 평가 작업 중단")
                with closing(review.db()) as con, con:
                    con.execute("""UPDATE auto_jobs SET current_run=NULL,state=CASE WHEN reserved>0 THEN '요금 확인 필요'
                                 WHEN state='실행 중' THEN '실행 오류' ELSE state END WHERE id=?""", (row["id"],))


def wake():
    threading.Thread(target=run, name="caife-auto-review", daemon=True).start()
