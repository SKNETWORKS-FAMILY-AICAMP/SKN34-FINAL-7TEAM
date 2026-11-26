import os
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .assistant_evidence import OrderEvidence, local_information_action
from .review_feedback import select_examples
from .openai_order import OrderProviderError, decide_order

router = APIRouter(prefix="/api/assistant")

TurnText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class HistoryEntry(BaseModel):
    role: Literal["customer", "assistant"]
    text: TurnText


class ScreenControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=150)


class OrderAssistantState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phase: Literal["home", "menu", "options", "review", "supplies", "payment", "confirm", "cancel_confirmation"]
    category: str = Field(min_length=1, max_length=80)
    controls: list[ScreenControl] = Field(default_factory=list, max_length=24)
    dining: Literal["매장 이용", "포장"] | None
    cart: list[dict] = Field(max_length=250)
    options: dict | None
    pending: dict | None
    rule_draft: dict | None
    checkout: dict | None


class OrderAssistantTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    transcript: TurnText
    history: list[HistoryEntry] = Field(max_length=8)
    state: OrderAssistantState
    catalog: list[dict] = Field(max_length=250)
    categories: list[str] = Field(max_length=40)


# Order and descriptions of these house selections are curated, independent of sales.
HOUSE_PICKS = {
    "커피": ("아메리카노", "카페라떼"), "티": ("녹차", "유자차"),
    "디카페인": ("디카페인 아메리카노", "디카페인 카페라떼"),
    "음료": ("딸기라떼", "핫초코"), "에이드&주스": ("레몬에이드", "딸기주스"),
    "스무디&프라페": ("밀크쉐이크", "블루베리요거트스무디"),
    "샌드위치": ("햄치즈에그 샌드위치", "에그마요 샌드위치"),
    "디저트": ("플레인크로플", "초콜릿칩 쿠키"),
}


def browse_reply(action, catalog, categories):
    category = action["category"]
    if category == "전체" and not action["picks"]:
        names = [c for c in ("커피", "음료", "티", "디저트") if c in categories] or sorted(categories - {"전체"})[:3]
        return (", ".join(names) + " 메뉴가 있어요. 어떤 종류를 보여드릴까요?") if names else "메뉴판을 열었어요."
    available = {item["name"] for item in catalog.values() if category in item.get("categories", [])}
    names = [catalog[key]["name"] for key in action["picks"]]
    if not names:
        names = [name for name in HOUSE_PICKS.get(category, ()) if name in available]
    if not names:
        return category + " 메뉴를 보여드릴게요."
    spoken = {"아메리카노": "깔끔한 아메리카노", "카페라떼": "우유가 들어간 카페라테"}
    return ", ".join(spoken.get(name, name) for name in dict.fromkeys(names)) + " 메뉴가 있어요."


def store_reply(topics, store):
    replies = []
    for topic in dict.fromkeys(topics):
        if topic == "hours":
            if "hours.open" in store and "hours.close" in store:
                replies.append(f'영업시간은 {store["hours.open"]["value"]}부터 {store["hours.close"]["value"]}까지예요.')
            else:
                replies.append("영업시간은 카운터 직원에게 문의해 주세요.")
        elif topic in store:
            value = store[topic]["value"]
            replies.append(f"화장실 비밀번호는 {value}예요." if topic == "restroom.passcode" else str(value))
        else:
            replies.append("카운터 직원에게 문의해 주세요.")
    return " ".join(dict.fromkeys(replies))


def catalog_context(catalog, categories):
    options = {}
    option_sets = {}
    menu_rows = []
    for item in catalog:
        option_ids = []
        for group in item.get("option_groups", []):
            for choice in group["choices"]:
                options[choice["id"]] = choice["label"]
                option_ids.append(choice["id"])
        option_key = tuple(option_ids)
        option_index = option_sets.setdefault(option_key, len(option_sets))
        menu_rows.append([item["id"], item["name"], item.get("temperature"), option_index, item.get("categories", [])])
    return {
        "categories": sorted(categories), "menu_fields": ["menu_id", "name", "temperature", "option_set_index", "categories"],
        "menus": menu_rows, "option_sets": list(option_sets), "option_labels": options,
    }


def previous_screen_reply(state):
    phase = state["phase"]
    if phase == "menu":
        warning = " 담은 메뉴가 있으면 지울지 먼저 확인해요." if state["cart"] else ""
        return "메뉴판 위쪽의 ‘처음으로’를 누르면 시작 화면으로 돌아갈 수 있어요." + warning
    return {
        "home": "지금은 시작 화면이에요.",
        "options": "아래쪽의 ‘취소’를 누르면 이 메뉴의 옵션 창을 닫고 메뉴판으로 돌아갈 수 있어요.",
        "review": "아래쪽의 ‘메뉴로 돌아가기’를 누르세요. 담은 메뉴는 그대로예요.",
        "supplies": "아래쪽의 ‘이전’을 누르면 주문 확인 화면으로 돌아가요.",
        "payment": "아래쪽의 ‘이전’을 누르면 일회용품 선택 화면으로 돌아가요.",
        "confirm": "아래쪽의 ‘이전’을 누르면 결제 방법 선택 화면으로 돌아가요.",
        "cancel_confirmation": "‘계속 주문하기’를 누르면 담은 메뉴를 유지하고 메뉴판으로 돌아가요.",
    }[phase]


def cart_reply(cart, line_ids):
    if not cart:
        return "아직 주문 목록에 담긴 메뉴가 없어요."
    selected = set(line_ids)
    descriptions = []
    for line in cart:
        if selected and line["line_id"] not in selected:
            continue
        temperature = {"ICE": "아이스 ", "HOT": "따뜻한 "}.get(line.get("temperature"), "")
        unit = "잔" if temperature else "개"
        description = f'{temperature}{line["name"]} {line["quantity"]}{unit}'
        if len(", ".join([*descriptions, description])) > 220:
            return (", ".join(descriptions) + " 등이 담겨 있어요. 전체 주문은 화면에서 확인해 주세요."
                    if descriptions else "담긴 메뉴는 화면의 주문 목록에서 확인해 주세요.")
        descriptions.append(description)
    return ", ".join(descriptions) + " 담겨 있어요."


def render_plan(plan, by_id, categories, repository, action, evidence=None, state=None):
    actions = [dict(step) for step in plan["actions"]]
    last = actions[-1]
    kind = last["type"]
    reply = None
    if kind == "show_category":
        reply = browse_reply(last, by_id, categories)
    elif kind == "store_info":
        reply = store_reply(last["topics"], repository.store)
    elif kind == "menu_details":
        item = by_id[last["menu_id"]]
        if last["field"] == "temperature":
            temperatures = {row.get("temperature") for row in by_id.values()
                            if row["name"] == item["name"] and row.get("group") == item.get("group")}
            labels = [label for temperature, label in (("HOT", "따뜻한 음료"), ("ICE", "차가운 음료"))
                      if temperature in temperatures]
            if len(labels) == 2:
                reply = f'{item["name"]}는 따뜻하게도, 차갑게도 주문할 수 있어요.'
            elif labels:
                reply = f'{item["name"]}는 {labels[0]}로 주문할 수 있어요.'
            else:
                reply = "선택 가능한 온도는 카운터 직원에게 확인해 주세요."
        elif last["field"] == "price":
            price = item.get("price")
            reply = f'{item["name"]} 가격은 {price:,}원이에요.' if isinstance(price, int) else "가격은 카운터 직원에게 문의해 주세요."
        else:
            reply = str(item.get("description_raw") or "메뉴 설명은 카운터 직원에게 문의해 주세요.")[:280]
    elif kind == "recommend_information":
        candidates = {item["menu_id"]:item["name"] for item in (evidence or {}).get("caffeine_free_menus", [])}
        ids = [last["first_menu_id"]]
        if last["second_menu_id"] is not None:
            ids.append(last["second_menu_id"])
        if any(key not in candidates or key not in by_id for key in ids):
            raise OrderProviderError("invalid_information_recommendation")
        names = list(dict.fromkeys(candidates[key] for key in ids))
        actions[-1] = {"type":"inform", "text":"카페인 0mg으로 표시된 음료로는 " + ", ".join(names) + "가 있어요."}
    elif kind == "read_cart":
        actions[-1] = {"type": "inform", "text": cart_reply(state["cart"], last["line_ids"])}
    elif kind == "answer_information":
        if (evidence or {}).get("caffeine_free_menus"):
            action = {"type":"inform", "text":"카페인 0mg으로 표시된 음료가 있어요. 어떤 종류를 원하세요?"}
        actions[-1] = action or {"type": "inform", "text": "등록된 자료로 확인하기 어려워요. 직원에게 문의해 주세요."}
    elif kind == "staff_request":
        reply = plan["customer_reply"] or "카운터 직원에게 요청해 주세요."
    elif kind == "off_topic":
        reply = "저는 카페 주문과 매장 이용을 도와드리는 직원이에요. 그 질문에는 답해 드리기 어려워요."
    elif kind == "press_control":
        control = next(control for control in state["controls"] if control["id"] == last["control_id"])
        actions[-1]["control_label"] = control["label"]
    elif kind == "explain_control":
        control = next(control for control in state["controls"] if control["id"] == last["control_id"])
        actions[-1] = {"type": "inform", "text": f'‘{control["label"]}’ 버튼이에요. {control["description"]}'}
    elif kind == "previous_screen_help":
        actions[-1] = {"type": "inform", "text": previous_screen_reply(state)}
    elif kind == "acknowledge":
        reply = "네, 편하게 계세요. 주문하실 때 말씀해 주세요."
    elif kind == "set_boundary":
        reply = "욕설은 삼가 주세요. 주문이나 매장 이용에 도움이 필요하시면 말씀해 주세요."
    elif kind == "cannot_help":
        reply = "어떤 도움이 필요하신지 조금 더 말씀해 주시겠어요?"
    elif kind in {"add_items", "set_cart_quantity", "set_dining"}:
        reply = plan["customer_reply"]
    if kind in {"store_info", "menu_details", "staff_request", "off_topic", "cannot_help", "set_boundary", "acknowledge"}:
        actions[-1] = {"type": "inform", "text": reply}
        reply = None
    return {"actions": actions, "customer_reply": reply}


@router.post("/turn")
def assistant_turn(turn: OrderAssistantTurn) -> dict:
    """Ask GPT for an order plan; the kiosk validates and applies allowed actions."""
    state = turn.state.model_dump()
    history = [entry.model_dump() for entry in turn.history]
    repository = OrderEvidence.from_storage()
    evidence = repository.select(turn.transcript, history, state)
    result = {"version": turn.version, "mode": "decision"}
    action = local_information_action(turn.transcript, evidence, turn.categories, state)
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        from .main import get_menus  # Use the same authoritative catalog as the kiosk.

        catalog = get_menus()["items"]
        by_id = {item["id"]: item for item in catalog}
        categories = {"전체"} | {category for item in catalog for category in item.get("categories", [])}
        try:
            examples = select_examples(turn.transcript, state, history)
            plan = decide_order(key, {
                **catalog_context(catalog, categories),
                **({"approved_examples": examples} if examples else {}),
                "transcript": turn.transcript, "history": history, "state": state,
                "matched_menu_ids": [item["menu_id"] for item in evidence["menus"]],
                "registered_information_available": action is not None,
                **({"caffeine_free_menus": evidence["caffeine_free_menus"]} if evidence.get("caffeine_free_requested") else {}),
            })
            actions = plan["actions"]
            validate_plan(actions, by_id, categories, state["cart"], state["controls"])
            rendered = render_plan(plan, by_id, categories, repository, action, evidence, state)
        except OrderProviderError:
            return {**result, "source": "unavailable", "actions": [
                {"type": "inform", "text": "지금 음성 주문을 처리하지 못했어요. 다시 말씀하시거나 화면에서 골라 주세요."},
            ]}
        return {**result, "source": "openai", "planned_actions": actions, **rendered}
    if action:
        return {**result, "source": "local_information", "actions": [action], "evidence": evidence}
    return {"version": turn.version, "mode": "rules", "evidence": evidence}


def validate_plan(actions, catalog, categories, cart=(), controls=()):
    information = {"read_cart", "store_info", "menu_details", "answer_information", "recommend_information", "staff_request", "off_topic", "cannot_help", "set_boundary", "acknowledge", "previous_screen_help"}
    terminal = information | {"ask", "open_checkout", "request_cancel", "show_category"}
    line_ids = {line.get("line_id") for line in cart}
    control_ids = {control["id"] for control in controls}
    for index, action in enumerate(actions):
        kind = action["type"]
        if (kind in terminal and index != len(actions) - 1
                or kind in {"cannot_help", "off_topic", "set_boundary", "acknowledge", "previous_screen_help"} and len(actions) != 1):
            raise OrderProviderError("invalid_sequence")
        if kind in {"press_control", "explain_control"} and (len(actions) != 1 or action["control_id"] not in control_ids):
            raise OrderProviderError("unavailable_screen_control")
        if kind == "show_category" and action["category"] not in categories:
            raise OrderProviderError("invalid_category")
        if kind == "show_category":
            for key in action["picks"]:
                if key not in catalog or (action["category"] != "전체" and action["category"] not in catalog[key].get("categories", [])):
                    raise OrderProviderError("invalid_recommendation")
        if kind == "menu_details" and action["menu_id"] not in catalog:
            raise OrderProviderError("invalid_menu")
        if kind == "read_cart" and (len(actions) != 1 or not set(action["line_ids"]) <= line_ids):
            raise OrderProviderError("invalid_cart_read")
        if kind == "set_cart_quantity" and action["line_id"] not in line_ids:
            raise OrderProviderError("invalid_cart_line")
        if kind == "ask" and any(item_id not in catalog for item in action["items"] for item_id in item["menu_ids"]):
            raise OrderProviderError("invalid_pending_item")
        if kind == "add_items":
            for line in action["items"]:
                item = catalog.get(line["menu_id"])
                if item is None:
                    raise OrderProviderError("invalid_menu")
                groups = {choice["id"]: group["id"] for group in item.get("option_groups", []) for choice in group["choices"]}
                ids = line["option_ids"]
                if any(key not in groups for key in ids) or len({groups[key] for key in ids}) != len(ids):
                    raise OrderProviderError("invalid_options")
