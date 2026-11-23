"""Expected kiosk states are defined before the agent sees a case."""
CASES = {
    "quantity": ("수량 변경", "한 잔으로 줄여 주세요", "수량_변경", 2, 1),
    "add": ("음료 추가", "아아 두 잔 주세요", "주문_추가", 0, 2),
    "remove": ("상품 삭제", "방금 담은 커피 빼 줘요", "주문_삭제", 2, 0),
    "category": ("커피 메뉴 보기", "커피 메뉴 좀 보여 줘요", "화면_조작", 0, 0),
    "clarify": ("모순된 온도 재질문", "뜨거운 아이스 아메리카노 주세요", None, 0, 0),
    "staff": ("직원 문의 안내", "포크 하나 주세요", None, 2, 2),
    "checkout": ("주문 확인 화면 열기", "이제 결제할게요", None, 2, 2),
    "hours": ("영업시간 안내", "몇 시까지 문 열어요?", None, 2, 2),
}


def case_spec(kind, items):
    title, example, label, before, after = CASES[kind]
    item = next(i for i in items if i["name"] == "아메리카노" and i.get("temperature") == "ICE")
    cart = [{"id": item["id"], "quantity": after, "options": []}] if after else []
    expected = {"cart": cart, "category": "커피" if kind == "category" else "전체",
                "phase": "review" if kind == "checkout" else "menu", "dining": "매장 이용",
                "pending": "temperature" if kind == "clarify" else None}
    return {"title": title, "example": example, "intent": label,
            "initial": [{"id": item["id"], "quantity": before}] if before else [],
            "expected": expected, "names": {i["id"]: i["name"] for i in [item]}}
