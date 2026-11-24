"""Fixed, reserved evaluation utterances. The actor sees only the current customer turn."""
from backend.app.review_feedback import normalized

SUITE_VERSION = "1"
CASES = {
    "quantity": ("수량 변경", "아까 두 잔 눌렀는데요, 제 것 한 잔만 남길게요."),
    "remove": ("주문 삭제", "그 아메리카노는 도로 빼 주시겠어요?"),
    "add": ("두 잔 추가", "아이스 아메리카노로 저랑 친구 거, 두 잔 담아 주셔요."),
    "option": ("두 잔 중 한 잔만 샷 추가", "아이스 아메리카노 둘인데 제 것 하나에만 샷 하나 더요."),
    "clarify": ("온도 재질문", "뜨겁게 해 주시고요, 아이스 아메리카노 한 잔이요."),
    "resume": ("매장 문의 후 주문 재개", "아까 고르던 라테요, 얼음 들어간 걸로 주시겠어요?"),
    "checkout": ("주문 확인으로 이동", "더 담을 건 없으니 계산할 내역 보여 주셔요."),
}
INTERRUPTION = "잠시만요, 이 카페 몇 시까지 열어요?"
RESERVED = {normalized(text) for _, text in CASES.values()} | {normalized(INTERRUPTION)}


def setup(key, items, case_spec):
    base = {"option":"add","resume":"add"}.get(key,key)
    spec = case_spec(base,items)
    text = CASES[key][1]
    expected = spec["expected"]
    extra = {}
    if key == "option":
        item = expected["cart"][0]["id"]
        expected["cart"] = [{"id":item,"quantity":1,"options":[]},{"id":item,"quantity":1,"options":["shot_1"]}]
    if key == "resume":
        variants = [i for i in items if i["name"] == "카페라떼" and i.get("temperature") in ("HOT","ICE")]
        pending = {"field":"temperature","items":[{"menu_ids":[i["id"] for i in variants],"quantity":1}],
                   "choices":["아이스","따뜻하게"]}
        extra = {"pending":pending,"history":[{"role":"customer","text":"카페라떼 한 잔이요."},
                                             {"role":"assistant","text":"아이스로 드릴까요, 따뜻하게 드릴까요?"}]}
        iced = next(i for i in variants if i["temperature"]=="ICE")
        expected["cart"]=[{"id":iced["id"],"quantity":1,"options":[]}]
    return text,spec,extra
