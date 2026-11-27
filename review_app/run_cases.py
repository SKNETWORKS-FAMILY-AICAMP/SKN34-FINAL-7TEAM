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

def varied_case(kind, items, serial):
    """Keep the answer independent of the generated customer's wording."""
    from random import Random
    spec = case_spec(kind, items)
    if kind not in ("add", "quantity", "remove"):
        return spec
    rng = Random(serial)
    choices = sorted((i for i in items if i.get("temperature") in ("HOT", "ICE")
                      and i.get("price") and i.get("id")), key=lambda i: i["id"])
    if not choices:
        return spec
    item = rng.choice(choices)
    name = ("아이스 " if item["temperature"] == "ICE" else "뜨거운 ") + item["name"]
    before = 0 if kind == "add" else rng.randint(2, 5)
    after = rng.randint(1, before - 1) if kind == "quantity" else rng.randint(1, 5) if kind == "add" else 0
    spec["initial"] = [{"id": item["id"], "quantity": before}] if before else []
    spec["expected"]["cart"] = [{"id": item["id"], "quantity": after, "options": []}] if after else []
    spec["names"] = {item["id"]: item["name"]}
    if kind == "add":
        spec["example"] = f"{name} {after}잔 주세요."
    elif kind == "quantity":
        spec["example"] = f"담은 {name} {before}잔을 {after}잔으로 줄여 주세요."
    else:
        spec["example"] = f"담은 {name} 전부 빼 주세요."
    return spec


def same_state(actual, expected):
    def ordered(lines):
        return sorted((r["id"],r["quantity"],tuple(sorted(r["options"]))) for r in lines)
    mismatches = []
    for key, expected_value in expected.items():
        if key == "cart":
            differs = ordered(actual[key]) != ordered(expected_value)
        elif key == "large_text":
            differs = actual.get(key, False) != expected_value
        else:
            differs = actual[key] != expected_value
        if differs:
            mismatches.append(key)
    return mismatches
