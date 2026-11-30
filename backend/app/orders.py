from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from sqlalchemy.exc import SQLAlchemyError

from .menus import get_menus, option_groups_for
from .order_storage import OrderConflict, store_order

router = APIRouter()


class OrderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    menu_id: str = Field(min_length=1, max_length=100)
    quantity: StrictInt = Field(ge=1, le=99)
    options: list[str] = Field(default_factory=list, max_length=4)


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    dining: Literal["매장 이용", "포장"]
    items: list[OrderItem] = Field(min_length=1, max_length=100)
    supplies: list[Literal["straw", "bag", "self"]] = Field(default_factory=list, max_length=3)
    payment_method: Literal["card", "easy", "naverpay", "kakaopay", "tosspay", "quick_transfer", "virtual_account", "mobile"]
    expected_total: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def validate_items_and_supplies(self):
        lines = [(item.menu_id, tuple(sorted(item.options))) for item in self.items]
        if len(lines) != len(set(lines)):
            raise ValueError("같은 메뉴와 옵션은 수량을 합쳐서 보내 주세요.")
        if len(self.supplies) != len(set(self.supplies)) or (
            "self" in self.supplies and len(self.supplies) > 1
        ):
            raise ValueError("일회용품 선택을 확인해 주세요.")
        return self


@router.post("/api/orders")
def create_order(order: OrderRequest) -> dict:
    """Persist a local unpaid order; this does not process payment or notify a store."""
    return save_order(order, complete=False)


@router.post("/api/orders/complete")
def complete_order(order: OrderRequest) -> dict:
    """Complete a local checkout without contacting a payment provider."""
    return save_order(order, complete=True)


def build_order_result(order: OrderRequest, *, complete: bool, payment_status: str) -> dict:
    menu_items = get_menus()["items"]
    by_id = {item["id"]: item for item in menu_items}
    if len(by_id) != len(menu_items):
        raise HTTPException(status_code=503, detail="메뉴 정보를 확인할 수 없어요.")
    lines = []
    for requested in order.items:
        item = by_id.get(requested.menu_id)
        if not item:
            raise HTTPException(status_code=400, detail="선택한 메뉴를 찾을 수 없어요.")
        price = item.get("price")
        if type(price) is not int or price < 0:
            raise HTTPException(status_code=400, detail="선택한 메뉴의 가격을 확인할 수 없어요.")
        choices = {}
        for group in option_groups_for(item):
            for choice in group["choices"]:
                choices[choice["id"]] = (group["id"], choice)
        selected_groups = set()
        selected_options = []
        for option_id in requested.options:
            entry = choices.get(option_id)
            if not entry or entry[0] in selected_groups:
                raise HTTPException(status_code=400, detail="선택할 수 없는 옵션입니다.")
            group_id, choice = entry
            selected_groups.add(group_id)
            selected_options.append({"id": choice["id"], "label": choice["label"], "price": choice["price"]})
        unit_price = price + sum(option["price"] for option in selected_options)
        lines.append({"menu_id": requested.menu_id, "name": item["name"],
                    "quantity": requested.quantity, "base_price": price,
                    "selected_options": selected_options, "unit_price": unit_price,
                    "line_total": unit_price * requested.quantity})
    total = sum(item["line_total"] for item in lines)
    if order.expected_total != total:
        raise HTTPException(status_code=409, detail="메뉴 가격이 변경됐어요. 주문 금액을 다시 확인해 주세요.")

    return {"order_id": str(uuid4()), "request_id": str(order.request_id),
            "created_at": datetime.now(timezone.utc).isoformat(), "dining": order.dining,
            "supplies": order.supplies, "payment_method": order.payment_method,
            "items": lines, "total": total, "status": "completed" if complete else "recorded",
            "payment_status": payment_status}


def save_order(order: OrderRequest, *, complete: bool) -> dict:
    payment_status = "simulated" if complete else "unpaid"
    try:
        return store_order(
            str(order.request_id),
            order.model_dump(mode="json"),
            payment_status,
            lambda: build_order_result(order, complete=complete, payment_status=payment_status),
        )
    except OrderConflict:
        raise HTTPException(status_code=409, detail="이미 사용한 주문 요청 번호입니다.") from None
    except (OSError, SQLAlchemyError):
        raise HTTPException(status_code=503, detail="주문을 저장하지 못했어요. 다시 시도해 주세요.") from None
