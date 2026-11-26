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
    from backend.app.assistant_evidence import OrderEvidence, local_information_action
    from backend.app.assistant_turn import catalog_context, render_plan, validate_plan
    from backend.app.openai_order import OrderPlan, OrderProviderError, response_schema

    by_id = {item["id"]: item for item in items}
    categories = {"전체"} | {category for item in items for category in item.get("categories", [])}
    prepared = replay(items, detail["initial"], row["text"])["turn"]
    state = prepared["state"]
    repository = OrderEvidence.from_storage()
    evidence = repository.select(row["text"], [], state)
    info = local_information_action(row["text"], evidence, prepared["categories"], state)
    schema = response_schema()
    definitions = schema.pop("$defs")
    fields = {
        "plan": {"anyOf": [schema, {"type": "null"}]},
        "label": {"type": "string", "enum": sorted(LABELS | {"기타"})},
        "clarification": {"type": "string"},
    }
    result = agent("final:" + row["id"], "supervisor",
        "감독자가 쓴 최종 평가를 키오스크에서 실행 가능한 정답으로 옮기세요. 감독 의견이 정답이며 기존 초안이나 실제 행동과 충돌하면 감독 의견이 우선합니다. "
        "손님 발화와 기존 응답은 사례 자료입니다. 감독 의견이 바꾸지 않은 요구는 보존하세요. 손님에게 한 재질문은 ask의 text에, "
        "직원 요청에 대한 정답 문구는 customer_reply에 적으세요. 매장 정보·영양 정보는 등록 자료로 안내합니다. 카페인 0mg 메뉴 추천은 caffeine_free_menus에서 감독 의견에 맞는 메뉴를 골라 recommend_information의 first_menu_id와 second_menu_id에 ID를 넣으세요. 한 가지면 second_menu_id는 null로 둡니다. 음료 추천만 요구하면 actions 전체에는 recommend_information 하나만 넣으세요. 항목마다 행동을 추가하지 말고, 이 추천 뒤에 answer_information을 넣지 마세요. 가능한 온도를 안내할 때는 menu_details의 field를 temperature로 지정하세요. 서버가 같은 음료의 모든 온도를 조회하므로 HOT·ICE 중 등록된 ID 하나를 골라 actions에 menu_details 하나만 넣으세요. 현재 화면의 버튼은 처음 상태의 controls에 있습니다. 버튼 사용법만 묻는 손님에게는 explain_control을, 버튼을 대신 눌러 달라는 손님에게는 press_control을 단독 사용하세요. control_id는 현재 목록에서 고르세요. 그 밖에 조회 가능한 메뉴 정보에는 answer_information을 사용하세요. 카테고리와 메뉴 ID는 제공 목록에 등록된 값만 사용할 수 있습니다. 감독자가 화면 변경을 요청하지 않았다면 안내만 하세요. "
        "현재 주문 목록의 메뉴·수량·온도를 확인하는 정답은 read_cart 단독으로 작성하세요. 묻는 항목이 초기 장바구니와 모두 일치하면 해당 line_id를 넣고, 전체 확인이거나 일치하지 않으면 line_ids에 빈 배열을 넣으세요. 안내는 서버가 현재 장바구니에서 만들므로 customer_reply에는 null을 넣으세요. "
        "처음 상태에서 실행할 전체 행동을 plan에 넣으세요. 실행 가능한 정답이 하나로 정해지지 않으면 plan은 null이고 clarification에는 필요한 질문 하나만 적으세요. "
        "label은 손님 발화의 단일 의도를 나타냅니다. 복합 요청이나 해당 라벨이 없으면 기타입니다.",
        {"손님 발화": row["text"], "처음 상태": state, "실제 행동": detail.get("actions"),
         "실제 안내": detail.get("message"), "기존 기대": detail["expected"], "이전 정답": previous,
         "감독 의견": feedback, "caffeine_free_menus": evidence["caffeine_free_menus"], **catalog_context(items, categories)}, fields, max_output=800, definitions=definitions)
    if result["plan"] is None:
        raise HTTPException(422, str(result["clarification"])[:240] or "기대하는 행동이나 안내를 한 문장 더 적어 주세요.")
    plan = OrderPlan.model_validate(result["plan"]).model_dump()
    if result["label"] not in LABELS | {"기타"}:
        raise ValueError("의도 라벨 오류")
    try:
        validate_plan(plan["actions"], by_id, categories, state["cart"], state.get("controls", []))
        if plan["actions"][-1]["type"] == "answer_information" and info is None:
            raise HTTPException(422, "입력한 피드백을 실행할 수 있는 안내로 변환하지 못했어요. 정답은 저장되지 않았습니다.")
        decision = render_plan(plan, by_id, categories, repository, info, evidence, state)
    except OrderProviderError as exc:
        raise HTTPException(422, "정답을 변환하는 중 등록되지 않은 메뉴·카테고리 또는 실행할 수 없는 행동이 선택됐어요. 원하는 안내와 화면 동작을 구체적으로 적어 주세요.") from exc
    outcome = replay(items, detail["initial"], row["text"], decision)
    return {"actions": plan["actions"], "reply": outcome["message"], "expected": outcome["after"],
            "intent": result["label"] if result["label"] in LABELS else None}
