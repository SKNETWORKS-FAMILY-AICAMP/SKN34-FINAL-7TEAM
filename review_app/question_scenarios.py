"""Create new customer situations and utterances with the question agent."""
from random import SystemRandom
from time import perf_counter

from pydantic import BaseModel, ConfigDict, Field

OPEN_KIND = "customer"
INTENT_KIND = {"주문_추가":"add", "수량_변경":"quantity", "주문_삭제":"remove"}
LABELS = {*INTENT_KIND, "메뉴_문의", "화면_조작", "주문_확인"}
PROMPT = """카페 키오스크 사용성 시험의 손님 역할입니다. 각 손님의 생활 상황과 직접 할 말을 처음부터 자유롭게 창작하세요.
고령 손님도 실제처럼 다양합니다. 표준어, 자연스러운 지역 방언, 생략, 머뭇거림, 자기 정정, 외국어나 언어 혼용을 필요에 따라 사용하세요. 누구의 말투도 희화화하지 마세요.
손님의 목적과 동행, 메뉴 이해도, 기호, 이미 담은 품목을 자유롭게 정하세요. 매장 이용, 추천, 가족을 위한 음료, 정보 문의, 중간 변경, 직원 도움, 카페 밖 요청 등 주제를 스스로 선택하고 다른 상황도 만드세요. 매장에 없는 메뉴를 물어봐도 됩니다. 매 질문이 주문일 필요는 없습니다.
text는 손님이 실제로 하는 첫 발화 하나, situation은 짧은 한국어 상황 설명입니다. 손님에게 숨은 기호를 발화에서 드러낸 조건처럼 채점하지 마세요.
rubric은 들은 말로 알 수 있는 요구와 적절한 행동의 기준입니다. 추천에는 여러 정답을 허용하고 요청 없이 담지 않습니다. 모호한 부분만 되묻고 매장 관련 정보는 등록 자료 기준으로 안내합니다.
initial은 손님이 말하기 직전 장바구니, expected는 그 발화만 듣고 처리한 직후 장바구니 전부입니다. 추천·정보·재질문·직원 요청이면 원래 장바구니를 보존합니다. 동일 메뉴의 서로 다른 옵션은 따로 담습니다.
장바구니에는 제공한 메뉴 번호와 유효한 옵션 ID만 씁니다. 처음 담긴 품목에는 옵션이 없습니다. 빈 장바구니는 []입니다.
상황을 만든 뒤 단일 의도가 분명한 경우만 학습 라벨 하나를 붙이고 복합 요청과 그 밖의 상황은 기타로 표시하세요. 발화와 평가 기준에는 실제 메뉴 이름을 쓰세요. 내부 메뉴 번호는 장바구니 필드에서만 사용합니다.
처리할 수 없는 조건을 몰래 생략하도록 기준을 만들지 마세요. 안내나 재질문으로 조건을 다뤄야 합니다.
묶음 안에서 서로 다른 목적과 말투를 사용하세요. 제공된 최근 주제와 비슷해도 상황이나 판단이 달라지면 허용합니다."""


class Line(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    menu: int = Field(ge=1)
    quantity: int = Field(ge=1, le=9)
    options: list[str] = Field(max_length=5)


class Scenario(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    situation: str = Field(min_length=1,max_length=240)
    text: str = Field(min_length=1,max_length=500)
    rubric: str = Field(min_length=1,max_length=500)
    label: str
    initial: list[Line] = Field(max_length=5)
    expected: list[Line] = Field(max_length=8)


def object_fields(fields):
    return {"type":"object","properties":fields,"required":list(fields),"additionalProperties":False}


def make_questions(agent, run_id, items, size, recent=()):
    rng = SystemRandom()
    pool = [item for item in items if item.get("price") is not None]
    # Include familiar drinks and rotate the rest of the real menu on every request.
    common = [item for item in pool if item["name"] in ("아메리카노","카페라떼","딸기라떼")]
    other = [item for item in pool if item not in common]
    menu = common + rng.sample(other,min(len(other),24))
    rng.shuffle(menu)
    allowed = [{c["id"]:g["id"] for g in item.get("option_groups",[]) for c in g["choices"]} for item in menu]
    line = object_fields({"menu":{"type":"integer"},"quantity":{"type":"integer"},
                          "options":{"type":"array","items":{"type":"string"}}})
    cart = {"type":"array","items":line}
    fields = object_fields({**{k:{"type":"string"} for k in ("situation","text","rubric")},
                            "label":{"type":"string","enum":sorted(LABELS|{"기타"})},
                            "initial":cart, "expected":cart})
    payload = {"질문 수":size,"최근 생성 주제":list(recent),
               "참고 메뉴":[[idx+1,m["name"],m.get("temperature"),list(allowed[idx])] for idx,m in enumerate(menu)]}
    started = perf_counter()
    result = agent(run_id,"question_generator",PROMPT,payload,
                   {"scenarios":{"type":"array","items":fields}},max_output=550*size+150)
    elapsed_ms = round((perf_counter() - started) * 1000)
    drafts = result.get("scenarios")
    if not isinstance(drafts,list) or len(drafts)!=size:
        raise ValueError("API가 요청한 개수의 질문을 반환하지 않았습니다.")
    source = {**result["generation_receipt"], "batch_size": size, "elapsed_ms": elapsed_ms}
    entries = []
    for raw in drafts:
        draft = Scenario.model_validate(raw)
        names = {}
        def lines(rows, initial=False):
            converted, seen = [], set()
            for row in rows:
                idx = row.menu-1
                if idx >= len(menu):
                    raise ValueError("생성한 장바구니에 없는 메뉴 번호가 있습니다.")
                opts = sorted(row.options)
                if (initial and opts) or not set(opts)<=allowed[idx].keys() or len({allowed[idx][o] for o in opts})!=len(opts):
                    raise ValueError("생성한 장바구니의 옵션이 유효하지 않습니다.")
                item = menu[idx]
                key = (item["id"],tuple(opts))
                if key in seen:
                    raise ValueError("생성한 장바구니에 중복된 줄이 있습니다.")
                seen.add(key)
                names[item["id"]] = item["name"]
                converted.append({"id":item["id"],"quantity":row.quantity,**({} if initial else {"options":opts})})
            return converted
        if draft.label not in LABELS|{"기타"}:
            raise ValueError("생성한 의도 라벨이 유효하지 않습니다.")
        kind = INTENT_KIND.get(draft.label,OPEN_KIND)
        spec = {"title":draft.situation,"example":draft.text,"rubric":draft.rubric,
                "intent":draft.label if draft.label in LABELS else None,"initial":lines(draft.initial,True),
                "expected":{"cart":lines(draft.expected)},"names":names,"generation":source}
        entries.append({"kind":kind,"text":draft.text,"spec":spec})
    return entries
