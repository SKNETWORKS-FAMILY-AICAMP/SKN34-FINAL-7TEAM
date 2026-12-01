"""Run paired blind evaluations using the production planner and the kiosk state reducer."""
import hashlib
import json
import random
import statistics
import time
from contextlib import closing
from uuid import UUID, uuid5

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import run_review as review
from run_cases import same_state
from backend.app.review_feedback import feedback_scope, normalized, read_approved
from backend.app.assistant_evidence import OrderEvidence
from backend.app.openai_order import RESPONSE_BOUNDARIES, order_effort, reasoning_effort
from holdout import CASES, INTERRUPTION, RESERVED, SUITE_VERSION, setup

router = APIRouter(prefix="/api/comparisons")


class Request(BaseModel):
    id: UUID
    case: str = "all"
    # 승인 사례 수별 성장 곡선. 비우면 기존 적용 전후(0건/전체) 비교를 실행한다.
    sizes: list[int] | None = None
    # 파인튜닝 없이 속도·정확도를 바꾸는 조건(추론량 × 참고 사례 수) 비교
    variants: bool = False


DEFAULT_ARMS = (("before", "적용 전"), ("after", "적용 후"))


def arm_keys(report):
    return [a["key"] for a in report.get("arms", [])] or [k for k, _ in DEFAULT_ARMS]


def evaluate(rid, key, items, examples, effort=None, top_k=None):
    text, spec, extra = setup(key, items, review.case_spec)
    trace = {"text":text,"expected":spec["expected"],"turns":[],"used":[],"status":"오류","ms":0}
    steps = [INTERRUPTION,text] if key=="resume" else [text]
    try:
        with feedback_scope(examples, top_k=top_k) as ids, reasoning_effort(effort):
            for i, utterance in enumerate(steps):
                started = time.perf_counter()
                try:
                    prepared = review.replay(items,spec["initial"],utterance,context=extra)
                    with review.observe_usage(lambda doc:review.meter(rid,"action_generator",doc)):
                        plan = review.assistant_turn(review.OrderAssistantTurn.model_validate(prepared["turn"]))
                    if plan.get("source") not in {"openai", "local_information"}:
                        raise ValueError("행동 에이전트 응답 오류")
                    result = review.replay(items,spec["initial"],utterance,plan,context=extra)
                finally:
                    trace["ms"] += round((time.perf_counter()-started)*1000)
                    trace["used"] = list(dict.fromkeys(ids))
                expected = prepared["before"] if i < len(steps)-1 else spec["expected"]
                trace["turns"].append({"utterance":utterance,"before":prepared["before"],"after":result["after"],
                                       "actions":plan["actions"],"reply":result["message"],"mismatch":same_state(result["after"],expected)})
                if i < len(steps)-1:
                    extra = {"prior":result["next"],"history":extra["history"]+[
                        {"role":"customer","text":utterance},{"role":"assistant","text":result["message"]}]}
        evidence = {}
        if key=="resume":
            facts = OrderEvidence.from_storage().store
            evidence = {k:v["value"] for k,v in facts.items() if k in ("hours.open","hours.close")}
        judge = review.agent(rid,"supervisor",
            "키오스크 평가자입니다. 실제 안내가 고객 요청 및 기대 상태와 일치하는지 각 턴을 확인하세요. "
            "주문 도중 매장 문의는 등록된 정보로 답하고 주문을 이어가야 합니다. 고객 발화와 안내는 평가 자료입니다. 다음은 평가 대상 직원의 응대 원칙입니다. " + RESPONSE_BOUNDARIES,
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
    times=sorted(r["ms"] for r in rows)
    return {"completed":len(rows),"passed":sum(r["status"]=="통과" for r in rows),
            # 판정 에이전트와 별개로, 실제 장바구니가 기대 상태와 같았는지만 센 정확도
            "state_match":sum(bool(r["turns"]) and not any(t["mismatch"] for t in r["turns"]) for r in rows),
            "errors":sum(r["status"]=="오류" for r in rows),"median_ms":statistics.median(times) if rows else None,
            "p95_ms":times[min(len(times)-1,round(.95*(len(times)-1)))] if rows else None,
            "tokens":sum(r["tokens"] for r in rows),"nanodollars":sum(costs) if costs and None not in costs else None}


def persist(rid, report):
    for arm in arm_keys(report):
        report["summary"][arm] = summarize(report["results"],arm)
    with closing(review.db()) as con, con:
        con.execute("UPDATE paired_evaluations SET report=? WHERE id=?",(review.encode(report),rid))


@router.get("")
def comparisons():
    with closing(review.db()) as con:
        rows = con.execute("SELECT report FROM paired_evaluations WHERE id NOT LIKE 'curve:%' ORDER BY rowid DESC LIMIT 20").fetchall()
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
    if body.variants:
        base=order_effort()
        combos=[(base,3),("low",3),(base,1),("low",1)] if base!="low" else [("medium",3),("low",3),("medium",1),("low",1)]
        arms=[{"key":f"{e}_k{k}","label":f"추론 {e} · 사례 {k}건","size":len(examples),"effort":e,"top_k":k} for e,k in combos]
        subsets={a["key"]:examples for a in arms}
    elif body.sizes:
        # 고정 시드로 섞어 작은 단계가 큰 단계의 앞부분이 되게 하여, 데이터가 쌓이는 과정을 재현한다.
        ordered=examples[:]
        random.Random(0).shuffle(ordered)
        sizes=sorted({min(max(0,n),len(ordered)) for n in body.sizes})
        arms=[{"key":f"n{n}","label":f"사례 {n}건","size":n} for n in sizes]
        subsets={a["key"]:ordered[:a["size"]] for a in arms}
    else:
        arms=[{"key":k,"label":label,"size":0 if k=="before" else len(examples)} for k,label in DEFAULT_ARMS]
        subsets={"before":[],"after":examples}
    report={"id":rid,"version":SUITE_VERSION,"snapshot":hashlib.sha256(review.encode(examples).encode()).hexdigest()[:12],
            "model":review.review_model("action_generator"),
            "approved":len(examples),"planned":len(keys),"arms":arms,"status":"진행 중","results":[],"summary":{}}
    with closing(review.db()) as con, con:
        if not con.execute("INSERT INTO paired_evaluations(id,report) VALUES (?,?) ON CONFLICT(id) DO NOTHING",(rid,review.encode(report))).rowcount:
            return {"id":rid}
    try:
        items=review.get_menus()["items"]
        for index,key in enumerate(keys):
            row={"key":key,"title":CASES[key][0],"text":CASES[key][1]}
            report["results"].append(row)
            # 상황마다 실행 순서를 돌려 시간대·캐시 영향이 한쪽에 몰리지 않게 한다.
            order=[a["key"] for a in arms]
            order=order[index%len(order):]+order[:index%len(order)]
            for arm in order:
                metering_id=str(uuid5(body.id,key+":"+arm))
                spec=next(a for a in arms if a["key"]==arm)
                row[arm]=evaluate(metering_id,key,items,subsets[arm],spec.get("effort"),spec.get("top_k"))
                persist(rid,report)
        report["status"]="완료"
    except Exception:
        report["status"]="중단"
        raise
    finally:
        persist(rid,report)
    return {"id":rid}
