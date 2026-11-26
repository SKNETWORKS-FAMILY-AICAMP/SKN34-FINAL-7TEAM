"""Convert a supervisor's written answer into a verified example using the kiosk's own actions."""
from hashlib import sha256

from fastapi import HTTPException
from pydantic import BaseModel, Field

from question_scenarios import LABELS


class FinalAnswer(BaseModel):
    feedback: str = Field(min_length=1, max_length=600)
    revision: str | None = Field(default=None, max_length=64)


def revision(example):
    return sha256(example.encode()).hexdigest() if example else None


def interpret(agent, replay, items, row, detail, previous, feedback):
    from backend.app.assistant_evidence import OrderEvidence
    from backend.app.assistant_turn import catalog_context, prepare_plan, public_context
    from backend.app.openai_order import REPLY_PROTOCOL, RESPONSE_BOUNDARIES, OrderPlan, OrderProviderError, response_schema

    by_id = {item["id"]: item for item in items}
    categories = {"전체"} | {category for item in items for category in item.get("categories", [])}
    prepared = replay(items, detail["initial"], row["text"])["turn"]
    state = prepared["state"]
    repository = OrderEvidence.from_storage()
    evidence = repository.select(row["text"], [], state)
    schema = response_schema()
    definitions = schema.pop("$defs")
    fields = {
        "plan": {"anyOf": [schema, {"type": "null"}]},
        "label": {"type": "string", "enum": sorted(LABELS | {"기타"})},
        "clarification": {"type": "string"},
    }
    result = agent("final:" + row["id"], "final_evaluator",
        "감독자가 쓴 최종 평가를 키오스크에서 실행 가능한 정답으로 옮기세요. 감독 의견이 정답이며 기존 초안이나 실제 행동과 충돌하면 감독 의견이 우선합니다. "
        "손님 발화와 기존 응답은 사례 자료입니다. 감독 의견이 바꾸지 않은 요구는 보존하세요. "
        "주문에 필요한 선택을 화면에도 표시하는 재질문은 ask를 사용하세요. 버튼을 실제 누르는 요청은 현재 controls의 ID로 press_control을 사용하세요. "
        "읽기만 하는 요청은 답변 문구를 직접 적으세요. 정답이 하나로 정해지지 않으면 plan을 null로 두고 clarification에 감독에게 확인할 사항 하나를 적으세요. "
        "label은 손님 발화의 단일 의도입니다. 복합 요청이나 해당 라벨이 없으면 기타입니다.\n"
        + REPLY_PROTOCOL + "\n" + RESPONSE_BOUNDARIES,
        {"손님 발화": row["text"], "처음 상태": state, "실제 행동": detail.get("actions"),
         "실제 안내": detail.get("message"), "기존 기대": detail["expected"], "이전 정답": previous,
         "감독 의견": feedback, "public_facts": public_context(repository, evidence, items, [], state),
         **catalog_context(items, categories)}, fields, max_output=800, definitions=definitions)
    if result["plan"] is None:
        raise HTTPException(422, str(result["clarification"])[:240] or "기대하는 행동이나 안내를 한 문장 더 적어 주세요.")
    if result["label"] not in LABELS | {"기타"}:
        raise ValueError("의도 라벨 오류")
    try:
        plan = OrderPlan.model_validate(result["plan"]).model_dump()
        decision = prepare_plan(plan, by_id, categories, state)
    except (OrderProviderError, ValueError) as exc:
        raise HTTPException(422, "정답의 안내 문구나 화면 동작을 검증하지 못했습니다. 정답은 저장되지 않았습니다.") from exc
    outcome = replay(items, detail["initial"], row["text"], decision)
    return {"actions": plan["actions"], "reply": outcome["message"], "expected": outcome["after"],
            "intent": result["label"] if result["label"] in LABELS else None}
