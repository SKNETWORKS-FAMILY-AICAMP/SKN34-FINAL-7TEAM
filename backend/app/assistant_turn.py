import os
import re
from datetime import time
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from .assistant_evidence import OrderEvidence, compact, local_information_action
from .review_feedback import select_examples, trial_feedback
from .openai_order import OrderPlan, OrderProviderError, decide_order

router = APIRouter(prefix="/api/assistant")

TurnText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
HOURS_ONLY = re.compile(
    r"(?:잠시만요)?(?:(?:오늘|여기|이카페|이매장)(?:은|는)?){0,2}"
    r"(?:영업시간(?:이|은)?(?:알려주세요|어떻게되나요|어떻게돼요|궁금해요)?"
    r"|(?:문(?:을|은)?|영업(?:을|은)?)?몇시(?:까지|부터|에)"
    r"(?:문(?:을|은)?|영업(?:을|은)?)?(?:열어요|여나요|닫아요|닫나요|해요|하나요|하시나요|하세요|예요))"
)
BROAD_MENU_REQUEST = re.compile(
    r"추천|종류|비교|다른|말고|대신|아니면|그리고|그리구|또는|추가로|메뉴판|뭐가?있|어떤메뉴|(?:잔|개)(?:이?랑|하고|와|과)"
)
ORDER_QUANTITY = re.compile(r"(?:[0-9]+|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)(?:잔|개)")


class HistoryEntry(BaseModel):
    role: Literal["customer", "assistant"]
    text: TurnText


class ScreenControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=150)


class CartQuantityScreen(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: str = Field(min_length=1, max_length=80)
    minimum: int = Field(ge=0, le=99)


class CartQuantityButtons(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decrease: str = Field(min_length=1, max_length=4)
    increase: str = Field(min_length=1, max_length=4)
    maximum: int = Field(ge=1, le=99)
    screens: dict[Literal["menu", "review"], CartQuantityScreen]


class OrderAssistantState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phase: Literal["home", "menu", "options", "review", "supplies", "payment", "confirm", "cancel_confirmation"]
    category: str = Field(min_length=1, max_length=80)
    large_text: bool = False
    controls: list[ScreenControl] = Field(default_factory=list, max_length=24)
    cart_quantity_buttons: CartQuantityButtons | None = None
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
        menu_rows.append([item["id"], item["name"], item.get("temperature"), option_index, item.get("categories", []), item.get("price")])
    return {
        "categories": sorted(categories), "menu_fields": ["menu_id", "name", "temperature", "option_set_index", "categories", "price_krw"],
        "menus": menu_rows, "option_sets": list(option_sets), "option_labels": options,
    }


def relevant_catalog(catalog, repository, transcript, state):
    message = compact(transcript)
    if state.get("rule_draft") or BROAD_MENU_REQUEST.search(message) or len(ORDER_QUANTITY.findall(message)) > 1:
        return catalog
    matched = repository.menu_ids(message)
    names = {item["name"] for item in catalog if item["id"] in matched}
    if len(names) != 1:
        return catalog

    context = [line.get("menu_id") for line in state["cart"]]
    context.append((state.get("options") or {}).get("menu_id"))
    pending_items = (state.get("pending") or {}).get("items")
    if isinstance(pending_items, list):
        for entry in pending_items:
            if isinstance(entry, dict) and isinstance(entry.get("menu_ids"), list):
                context.extend(entry["menu_ids"])
    contextual_ids = {menu_id for menu_id in context if isinstance(menu_id, str)}
    return [item for item in catalog if item["name"] in names or item["id"] in contextual_ids]


def store_hours_reply(message, facts):
    if not HOURS_ONLY.fullmatch(message):
        return None
    try:
        opened = time.fromisoformat(facts["hours.open"]["value"])
        closed = time.fromisoformat(facts["hours.close"]["value"])
    except (KeyError, TypeError, ValueError):
        return None

    def spoken(value):
        period = "오후" if value.hour >= 12 else "오전"
        minutes = f" {value.minute}분" if value.minute else ""
        return f"{period} {value.hour % 12 or 12}시{minutes}"

    if "몇시까지" in message or "닫" in message:
        return f"{spoken(closed)}까지 영업해요."
    if "몇시부터" in message or "열" in message or "여나요" in message:
        return f"{spoken(opened)}에 문을 열어요."
    return f"{spoken(opened)}부터 {spoken(closed)}까지 영업해요."


def public_context(repository, evidence, catalog, transcript_history, state):
    menu_index = {item["id"]: item for item in catalog}
    candidates = list(dict.fromkeys([
        *(item["menu_id"] for item in evidence["menus"]),
        (state.get("options") or {}).get("menu_id"),
        *(line.get("menu_id") for line in state["cart"]),
        *(menu_id for entry in reversed(transcript_history) if entry["role"] == "customer"
          for menu_id in sorted(repository.menu_ids(compact(entry["text"])))),
    ]))
    menus = []
    for menu_id in [key for key in candidates if key in menu_index][:12]:
        current = menu_index[menu_id]
        facts = repository.menus.get(menu_id, {}).get("menu_facts", {})
        row = {"menu_id": menu_id, "name": current["name"], "temperature": current.get("temperature"),
               "categories": current.get("categories", []), "description": current.get("description_raw"), "price_krw": current.get("price")}
        shots = facts.get("base_shots") or {}
        if facts.get("is_decaf"):
            row["is_decaf"] = True
        if shots.get("status") == "available" and (not facts.get("is_decaf") or shots.get("policy") == "king"):
            row["base_shots"] = shots["value"]
        volume = facts.get("serving_size") or {}
        if volume.get("status") == "available":
            row["serving_size"] = {key: volume.get(key) for key in ("value", "unit", "kind", "basis")}
        row["nutrition"] = {
            name: {key: metric.get(key) for key in ("value", "unit", "basis")}
            for name, metric in (facts.get("nutrition") or {}).items()
            if metric.get("status") == "available" and metric.get("value") is not None
        }
        allergens = facts.get("allergens") or {}
        if allergens.get("status") == "available":
            row["allergens"] = {key: allergens.get(key) for key in ("items", "cross_contact", "absence_can_be_confirmed")}
        menus.append(row)
    return {
        "store": {key: fact["value"] for key, fact in repository.store.items()},
        "matched_menus": menus,
        "caffeine_free_menus": evidence["caffeine_free_menus"],
        "base_shots_policy": evidence.get("base_shots_policy", {}),
    }


def prepare_plan(plan, catalog, categories, state):
    actions = plan["actions"]
    validate_plan(actions, catalog, categories, state["cart"], state.get("controls", []))
    reply = plan["customer_reply"]
    if actions:
        last = actions[-1]
        if last["type"] == "press_control":
            label = next(control["label"] for control in state["controls"] if control["id"] == last["control_id"])
            actions = [{**last, "control_label": label}]
        if last["type"] in {"ask", "request_cancel"} or last.get("control_id") in {"start_home", "reset_order", "keep_order"}:
            reply = None
        elif last["type"] == "show_category" and reply is None:
            reply = browse_reply(last, catalog, categories)
    return {"actions": actions, "customer_reply": reply}


@router.post("/turn")
def assistant_turn(turn: OrderAssistantTurn) -> dict:
    """Ask GPT for an order plan; the kiosk validates and applies allowed actions."""
    state = turn.state.model_dump()
    history = [entry.model_dump() for entry in turn.history]
    repository = OrderEvidence.from_storage()
    result = {"version": turn.version, "mode": "decision"}
    trial = trial_feedback()
    if not trial and (reply := store_hours_reply(compact(turn.transcript), repository.store)):
        return {**result, "source": "local_information", "planned_actions": [],
                "actions": [{"type": "inform", "text": reply}], "customer_reply": reply}
    evidence = repository.select(turn.transcript, history, state)
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if key:
        from .menus import get_menus  # Use the same authoritative catalog as the kiosk.

        catalog = get_menus()["items"]
        by_id = {item["id"]: item for item in catalog}
        categories = {"전체"} | {category for item in catalog for category in item.get("categories", [])}
        try:
            examples = select_examples(turn.transcript, state, history)
            candidates = relevant_catalog(catalog, repository, turn.transcript, state)
            plan = OrderPlan.model_validate(decide_order(key, {
                **catalog_context(candidates, categories),
                **({"menu_selection_is_limited": True} if candidates is not catalog else {}),
                **({"approved_examples": examples} if examples else {}),
                **({"trial_feedback": trial} if trial else {}),
                "transcript": turn.transcript, "history": history, "state": state,
                "public_facts": public_context(repository, evidence, catalog, history, state),
            })).model_dump()
            rendered = prepare_plan(plan, by_id, categories, state)
        except (OrderProviderError, ValidationError):
            return {**result, "source": "unavailable", "actions": [
                {"type": "inform", "text": "지금 음성 주문을 처리하지 못했어요. 다시 말씀하시거나 화면에서 골라 주세요."},
            ]}
        return {**result, "source": "openai", "planned_actions": plan["actions"], **rendered}
    action = local_information_action(turn.transcript, evidence, turn.categories, state)
    if action:
        return {**result, "source": "local_information", "actions": [action], "evidence": evidence}
    return {"version": turn.version, "mode": "rules", "evidence": evidence}


def validate_plan(actions, catalog, categories, cart=(), controls=()):
    terminal = {"ask", "open_checkout", "request_cancel", "show_category"}
    line_ids = {line.get("line_id") for line in cart}
    control_ids = {control["id"] for control in controls}
    for index, action in enumerate(actions):
        kind = action["type"]
        if kind in terminal and index != len(actions) - 1:
            raise OrderProviderError("invalid_sequence")
        if kind == "press_control" and (len(actions) != 1 or action["control_id"] not in control_ids):
            raise OrderProviderError("unavailable_screen_control")
        if kind == "show_category" and action["category"] not in categories:
            raise OrderProviderError("invalid_category")
        if kind == "show_category":
            for key in action["picks"]:
                if key not in catalog or (action["category"] != "전체" and action["category"] not in catalog[key].get("categories", [])):
                    raise OrderProviderError("invalid_recommendation")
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
