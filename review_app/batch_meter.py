"""Limit paid review work before each provider request, including the action model."""
import json
import os
import re
from contextvars import ContextVar
from contextlib import closing, contextmanager

from store import connect
from backend.app.openai_order import DEFAULT_MODEL, order_model

# Nanodollars per token, standard input / cached input / output.
RATES = {
    "gpt-4.1-mini": (400, 100, 1600),
    "gpt-5.4-mini": (750, 75, 4500),
    "gpt-5.4": (2500, 250, 15000),
    "gpt-6.2-sol": (2000, 100, 10000),
}
_current_job = ContextVar("review_batch", default=None)


def review_model(role):
    if role in {"supervisor", "final_evaluator"}:
        return os.environ.get("CAIFE_JUDGE_MODEL") or DEFAULT_MODEL
    if role == "question_generator":
        return os.environ.get("CAIFE_QUESTION_MODEL") or DEFAULT_MODEL
    return order_model()


def price_nanodollars(model, inputs, outputs, cached):
    rates = RATES.get(re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model))
    if rates is None:
        return None
    return (inputs - (cached or 0)) * rates[0] + (cached or 0) * rates[1] + outputs * rates[2]


def reserve(body):
    jid = _current_job.get()
    if jid is None:
        return
    # UTF-8 bytes conservatively bound tokens of text, instructions and schema.
    size = len(json.dumps(body, ensure_ascii=False).encode()) + 2048
    ceiling = price_nanodollars(body["model"], size, body["max_output_tokens"], 0)
    with closing(connect()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM auto_jobs WHERE id=?", (jid,)).fetchone()
        if row["state"] != "실행 중":
            raise RuntimeError("자동 실행 중지")
        if ceiling is None or row["reserved"] or row["spent"] + ceiling > row["budget"]:
            reason = "요금 확인 필요" if ceiling is None or row["reserved"] else "예산 한도"
            con.execute("UPDATE auto_jobs SET state=? WHERE id=?", (reason, jid))
        else:
            con.execute("UPDATE auto_jobs SET reserved=? WHERE id=?", (ceiling, jid))
            return
    raise RuntimeError(reason)


def settle(con, actual):
    jid = _current_job.get()
    if jid is None:
        return
    if actual is None:
        con.execute("UPDATE auto_jobs SET state='요금 확인 필요' WHERE id=?", (jid,))
    else:
        con.execute("UPDATE auto_jobs SET spent=spent+?,reserved=0 WHERE id=?", (actual,jid))


@contextmanager
def billed_job(jid):
    from backend.app.provider_usage import guard_requests
    token = _current_job.set(jid)
    try:
        with guard_requests(reserve):
            yield
    finally:
        _current_job.reset(token)
