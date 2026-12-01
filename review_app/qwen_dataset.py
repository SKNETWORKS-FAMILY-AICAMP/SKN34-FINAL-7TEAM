"""Build action-only supervised examples and replay their approved targets."""
import hashlib
import json
import os
import subprocess
import sys
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(os.environ.get("CAIFE_PROJECT_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT))

from backend.app.assistant_evidence import OrderEvidence, compact
from backend.app.assistant_turn import prepare_plan
from backend.app.menus import get_menus
from backend.app.openai_order import OrderPlan, OrderProviderError
from backend.app.review_feedback import normalized
from backend.app.review_postgres import connect_postgres
from backend.app.vector_client import embedding_text
from holdout import CASES, RESERVED, setup
from run_cases import case_spec, same_state

SYSTEM = (
    "당신은 CAIFE 키오스크 행동 에이전트입니다. 현재 주문 상태와 등록된 후보로 판단하여 "
    "JSON 한 줄로 {\"actions\":[...]}를 반환합니다. 메뉴 ID와 옵션 ID는 후보에서 선택합니다. "
    "동작 이름은 add_items, set_cart_quantity, set_dining, show_category, ask, "
    "press_control, open_checkout, request_cancel입니다. 안내만 필요한 경우 actions는 빈 배열입니다. "
    "확실하지 않은 주문은 묻고, 주문 확인과 결제 실행을 구분합니다."
)


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def read_approvals():
    with connect_postgres() as db:
        active = db.execute("""SELECT EXISTS (SELECT 1 FROM auto_jobs WHERE state='실행 중')
            OR EXISTS (SELECT 1 FROM kiosk_runs WHERE status='진행 중')""").fetchone()[0]
        rows = list(db.execute("""SELECT a.run_id,a.example,r.detail,r.status
            FROM run_approvals a JOIN kiosk_runs r ON r.id=a.run_id
            LEFT JOIN triage_log t ON t.run_id=r.id
            WHERE COALESCE(t.disposition,'') <> '학습 제외'
            ORDER BY r.rowid DESC"""))
    signature = hashlib.sha256(encode([list(row) for row in rows]).encode()).hexdigest()
    return active, rows, signature


def protected_questions():
    blocked = set(RESERVED)
    intents = ROOT / "data/intents/processed"
    dialogue = ROOT / "data/dialogue/processed"
    for path in (
        intents / "validation.jsonl", intents / "test.jsonl",
        dialogue / "dialogue_development.jsonl", dialogue / "dialogue_holdout.jsonl",
    ):
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                if line.strip():
                    row = json.loads(line)
                    blocked.add(normalized(row.get("text") or row["utterance"]))
    return blocked


class Dataset:
    def __init__(self):
        self.items = get_menus()["items"]
        self.by_id = {row["id"]: row for row in self.items}
        self.evidence = OrderEvidence.from_storage()
        self.blocked = protected_questions()

    def replay(self, text, initial, decision=None, context=None):
        payload = {"items": self.items, "text": text, "initial": initial,
                   "decision": decision, "context": context or {}}
        process = subprocess.run(
            ["node", str(Path(__file__).with_name("kiosk_replay.mjs"))],
            input=encode(payload), encoding="utf-8", capture_output=True, check=True, timeout=10,
        )
        return json.loads(process.stdout)

    def prompt(self, prepared):
        turn = prepared["turn"]
        state = turn["state"]
        text = turn["transcript"]
        visible = [row["menu_id"] for row in turn["catalog"]]
        history = [row["text"] for row in turn["history"] if row["role"] == "customer"]
        for utterance in [text, *history[-2:]]:
            visible.extend(sorted(self.evidence.menu_ids(compact(embedding_text(utterance)))))
        if not visible:
            visible.extend(row["id"] for row in self.items if row["name"] in ("아메리카노", "카페라떼", "유자차"))
        menus = [self.by_id[key] for key in list(dict.fromkeys(visible))[:12] if key in self.by_id]
        data = {
            "text": text, "history": turn["history"][-2:],
            "state": {key: state[key] for key in ("phase", "cart", "pending", "dining", "category")},
            "controls": [[row["id"], row["label"]] for row in state["controls"]],
            "menus": [[item["id"], item["name"], item.get("temperature"),
                       [choice["id"] for group in item.get("option_groups", []) for choice in group["choices"]]]
                      for item in menus],
        }
        return data

    def apply(self, actions, prepared, text, initial, context=None):
        plan = OrderPlan.model_validate({
            "actions": actions,
            "customer_reply": None if actions else "확인해 드릴게요.",
        }).model_dump()
        turn = prepared["turn"]
        decision = prepare_plan(plan, self.by_id, set(turn["categories"]), turn["state"])
        return self.replay(text, initial, decision, context)["after"]

    def build(self, rows):
        buckets = defaultdict(deque)
        for _, approval, run_detail, status in rows:
            sample, detail = json.loads(approval), json.loads(run_detail)
            text = sample["text"]
            if normalized(text) in self.blocked:
                continue
            actions = sample.get("actions")
            if actions is None:
                if status != "통과" or detail.get("mismatch"):
                    continue
                actions = detail.get("planned_actions")
            if not isinstance(actions, list):
                continue
            try:
                initial = detail["initial"]
                prepared = self.replay(text, initial)
                if prepared["before"] != sample["before"]:
                    continue
                data = self.prompt(prepared)
                shown = {row[0] for row in data["menus"]}
                referenced = {item["menu_id"] for action in actions if action.get("type") == "add_items"
                              for item in action["items"]}
                referenced.update(menu_id for action in actions if action.get("type") == "ask"
                                  for item in action["items"] for menu_id in item["menu_ids"])
                if not referenced <= shown:
                    continue
                if same_state(self.apply(actions, prepared, text, initial), sample["expected"]):
                    continue
            except (TypeError, ValueError, KeyError, OrderProviderError, subprocess.SubprocessError):
                continue
            kind = actions[-1]["type"] if actions else "inform"
            buckets[kind].append((data, {"actions": actions}))
        results = []
        while buckets:
            for kind in list(buckets):
                results.append(buckets[kind].popleft())
                if not buckets[kind]:
                    del buckets[kind]
        return results

    def holdout(self):
        for key in CASES:
            text, spec, context = setup(key, self.items, case_spec)
            prepared = self.replay(text, spec["initial"], context=context)
            yield text, spec, context, prepared, self.prompt(prepared)
