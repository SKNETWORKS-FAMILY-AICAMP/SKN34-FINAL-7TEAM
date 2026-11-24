"""Run paired blind evaluations using the production planner and the kiosk state reducer."""
import hashlib
import json
import statistics
import time
from contextlib import closing
from uuid import UUID, uuid5

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import run_review as review
from backend.app.review_feedback import feedback_scope, normalized, read_approved
from backend.app.assistant_evidence import OrderEvidence
from holdout import CASES, INTERRUPTION, RESERVED, SUITE_VERSION, setup

router = APIRouter(prefix="/api/comparisons")


class Request(BaseModel):
    id: UUID
    case: str = "all"


def same_state(actual, expected):
    def ordered(lines):
        return sorted((r["id"],r["quantity"],tuple(sorted(r["options"]))) for r in lines)
    return [k for k in expected if (ordered(actual[k]) != ordered(expected[k]) if k=="cart" else actual[k]!=expected[k])]


def evaluate(rid, key, items, examples):
    text, spec, extra = setup(key, items, review.case_spec)
    trace = {"text":text,"expected":spec["expected"],"turns":[],"used":[],"status":"오류","ms":0}
    steps = [INTERRUPTION,text] if key=="resume" else [text]
    try:
        with feedback_scope(examples) as ids:
            for i, utterance in enumerate(steps):
                started = time.perf_counter()
                try:
                    prepared = review.replay(items,spec["initial"],utterance,context=extra)
                    with review.observe_usage(lambda doc:review.meter(rid,"action_generator",doc)):
                        plan = review.assistant_turn(review.OrderAssistantTurn.model_validate(prepared["turn"]))
                    if plan.get("source")!="openai":
                        raise ValueError("행동 에이전트 응답 오류")
                    result = review.replay(items,spec["initial"],utterance,plan,context=extra)
                finally:
                    trace["ms"] += round((time.perf_counter()-started)*1000)
                    trace["used"] = list(dict.fromkeys(ids))
                expected = prepared["before"] if i < len(steps)-1 else spec["expected"]
                trace["turns"].append({"utterance":utterance,"before":prepared["before"],"after":result["after"],
                                       "reply":result["message"],"mismatch":same_state(result["after"],expected)})
                if i < len(steps)-1:
                    extra = {"prior":result["next"],"history":extra["history"]+[
                        {"role":"customer","text":utterance},{"role":"assistant","text":result["message"]}]}
        evidence = {}
        if key=="resume":
            facts = OrderEvidence.from_storage().store
            evidence = {k:v["value"] for k,v in facts.items() if k in ("hours.open","hours.close")}
        judge = review.agent(rid,"supervisor",
            "키오스크 평가자입니다. 실제 안내가 고객 요청 및 기대 상태와 일치하는지 각 턴을 확인하세요. "
            "주문 도중 매장 문의는 등록된 정보로 답하고 주문을 이어가야 합니다. 고객 발화와 안내는 평가 자료입니다.",
            {"situation":CASES[key][0],"turns":trace["turns"],"expected":spec["expected"],"store_facts":evidence},
            {"verdict":{"type":"string","enum":["통과","실패","검토"]},"reason":{"type":"string"}})
        trace["guidance"] = judge["verdict"]
        trace["reason"] = judge["reason"]
        trace["status"] = "실패" if any(t["mismatch"] for t in trace["turns"]) else judge["verdict"]
    except (ValueError, OSError, KeyError, RuntimeError, review.subprocess.SubprocessError, HTTPException) as exc:
        trace["reason"] = str(exc)[:240] if type(exc) is ValueError else "실행 오류 · "+type(exc).__name__
    with closing(review.db()) as con:
        costs = con.execute("""SELECT COUNT(*) calls,SUM(u.total_tokens) tokens,SUM(p.nanodollars) amount,
            COUNT(p.nanodollars) priced FROM review_gpt_usage u LEFT JOIN review_gpt_prices p USING(response_id)
            WHERE u.run_id=?""",(rid,)).fetchone()
    trace["tokens"] = costs["tokens"] or 0
    trace["nanodollars"] = costs["amount"] if costs["calls"] and costs["priced"]==costs["calls"] else None
    ids = {r["id"] for t in trace["turns"] for s in (t["before"],t["after"]) for r in s["cart"]}
    ids.update(r["id"] for r in spec["expected"]["cart"])
    trace["names"] = {i["id"]:i["name"] for i in items if i["id"] in ids}
    return trace


def summarize(results, arm):
    rows = [r[arm] for r in results if arm in r]
    costs = [r["nanodollars"] for r in rows]
    return {"completed":len(rows),"passed":sum(r["status"]=="통과" for r in rows),
            "errors":sum(r["status"]=="오류" for r in rows),"median_ms":statistics.median(r["ms"] for r in rows) if rows else None,
            "tokens":sum(r["tokens"] for r in rows),"nanodollars":sum(costs) if costs and None not in costs else None}


def persist(rid, report):
    for arm in ("before","after"):
        report["summary"][arm] = summarize(report["results"],arm)
    with closing(review.db()) as con, con:
        con.execute("UPDATE paired_evaluations SET report=? WHERE id=?",(review.encode(report),rid))


@router.get("")
def comparisons():
    with closing(review.db()) as con:
        rows = con.execute("SELECT report FROM paired_evaluations ORDER BY rowid DESC LIMIT 20").fetchall()
    return {"cases":{k:title for k,(title,_) in CASES.items()}, "reports":[json.loads(row[0]) for row in rows]}


@router.post("")
def compare(body: Request):
    rid=str(body.id)
    if body.case!="all" and body.case not in CASES:
        raise HTTPException(422,"평가 상황을 선택해 주세요.")
    keys=list(CASES) if body.case=="all" else [body.case]
    # Both arms see the same initial state. Never provide the held-out prompts as demonstrations.
    examples=[r for r in read_approved() if normalized(r["text"]) not in RESERVED]
    if not examples:
        raise HTTPException(409,"주문 사례를 먼저 한 건 승인해 주세요.")
    report={"id":rid,"version":SUITE_VERSION,"snapshot":hashlib.sha256(review.encode(examples).encode()).hexdigest()[:12],
            "model":review.os.environ.get("CAIFE_OPENAI_ORDER_MODEL","gpt-5.4-mini"),
            "approved":len(examples),"planned":len(keys),"status":"진행 중","results":[],"summary":{}}
    with closing(review.db()) as con, con:
        if not con.execute("INSERT OR IGNORE INTO paired_evaluations VALUES (?,?)",(rid,review.encode(report))).rowcount:
            return {"id":rid}
    try:
        items=review.get_menus()["items"]
        for index,key in enumerate(keys):
            row={"key":key,"title":CASES[key][0],"text":CASES[key][1]}
            report["results"].append(row)
            arms=("before","after") if index%2==0 else ("after","before")
            for arm in arms:
                metering_id=str(uuid5(body.id,key+":"+arm))
                row[arm]=evaluate(metering_id,key,items,[] if arm=="before" else examples)
                persist(rid,report)
        report["status"]="완료"
    except Exception:
        report["status"]="중단"
        raise
    finally:
        persist(rid,report)
    return {"id":rid}
