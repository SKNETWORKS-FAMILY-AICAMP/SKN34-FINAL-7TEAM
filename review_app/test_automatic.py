import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import automatic
import batch_meter
import run_review as review
import store


class AutomaticReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(store, "DB_PATH", Path(tmp.name)/"runs.db"))
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="offline", CAIFE_REVIEW_DB=str(Path(tmp.name)/"runs.db")))
        self.enterContext(patch.object(automatic,"wake"))
        automatic.initialize()

    def test_pilot_runs_without_manual_questions(self):
        from backend.app.provider_usage import before_request, record_response
        def receipt(role):
            return {"id":str(uuid4()),"model":batch_meter.review_model(role),
                    "usage":{"input_tokens":100,"output_tokens":20,"total_tokens":120}}
        def agent(run_id, role, instructions, payload, fields, max_output=350):
            before_request({"model":batch_meter.review_model(role),"max_output_tokens":max_output})
            review.meter(run_id,role,receipt(role))
            if role=="question_generator":
                if "utterances" in fields:
                    self.assertEqual(payload["발화별 범위"], ["cafe"] * 3)
                    return {"utterances":[{"text":text,"situation":"방문 손님"} for text in
                            ("쪼매 쉬었다 가도 됩니꺼","몇 시까지 문 열어요?","Is there a quiet seat?")],
                            "generation_receipt":{"model":"offline","response_id":"test-pack"}}
                self.assertEqual(payload["확정 발화"][1]["text"],"몇 시까지 문 열어요?")
                return {"annotations":[{"number":i,"rubric":f"{i}번 기준","preserve_state":True,
                        "scope":"cafe","label":"기타","initial":[],"expected":[]} for i in (3,1,2)],
                        "generation_receipt":{"model":"offline","response_id":"annotation-pack"}}
            return {"verdict":"검토","certain":False,"reason":"해석이 모호함"}
        def action(turn):
            before_request({"model":batch_meter.review_model("action_generator"),"max_output_tokens":600})
            record_response(receipt("action_generator"))
            return {"source":"openai","actions":[{"type":"show_category","category":"커피","picks":[]}],"customer_reply":"어떻게 도와드릴까요?"}
        with patch.object(review,"agent",side_effect=agent), patch.object(review,"assistant_turn",side_effect=action):
            automatic.start(automatic.Job(target=3,budget_cents=100))
            automatic.run()
        job=automatic.latest()["job"]
        self.assertEqual((job["state"],job["evaluated"],job["reserved"]),("완료",3,0), [r["detail"].get("error") for r in review.dashboard()["runs"]])
        dashboard=review.dashboard("내 검토 대기")
        self.assertEqual(dashboard["usage_total"]["total"],8*120)
        self.assertEqual(job["spent"],dashboard["usage_total"]["nanodollars"])
        self.assertEqual(dashboard["waiting"],3)
        hours = next(r for r in dashboard["runs"] if r["text"]=="몇 시까지 문 열어요?")
        self.assertEqual(hours["detail"]["rubric"],"2번 기준")
        self.assertEqual(hours["detail"]["generation"]["annotation_response_id"],"annotation-pack")
        self.assertEqual(hours["detail"]["generation"]["scope"],"cafe")
        self.assertTrue(all(r["kind"]=="customer" and r["detail"]["generation"]["response_id"]=="test-pack" for r in dashboard["runs"]))

    def test_failed_case_is_corrected_once_and_only_verified_feedback_is_published(self):
        from backend.app import assistant_turn as planner
        from backend.app.provider_usage import before_request, record_response

        items = review.get_menus()["items"]
        spec = review.case_spec("quantity", items)
        correction = "이미 담은 음료의 최종 수량을 한 잔으로 줄이세요."
        for pass_retry in (True, False):
            text = "담긴 양을 최종 한 잔으로 줄여 주오" if pass_retry else "주문 목록에서 음료는 한 잔만 남겨주셔요"
            rid = uuid4()
            job = automatic.start(automatic.Job(target=1, budget_cents=100))["job"]

            def receipt():
                return {"id":str(uuid4()), "model":batch_meter.review_model("supervisor"),
                        "usage":{"input_tokens":100,"output_tokens":20,"total_tokens":120}}

            def order(key, payload):
                before_request({"model":batch_meter.review_model("action_generator"), "max_output_tokens":600})
                record_response(receipt())
                self.assertNotIn(text, {example["text"] for example in payload.get("approved_examples", [])})
                self.assertNotIn("trial_feedback", payload)
                return {"actions":[{"type":"set_cart_quantity","line_id":payload["state"]["cart"][0]["line_id"],
                                    "quantity":2}], "customer_reply":None}

            def judge(run_id, role, instructions, payload, fields, **kwargs):
                before_request({"model":batch_meter.review_model(role), "max_output_tokens":kwargs.get("max_output", 350)})
                review.meter(run_id, role, receipt())
                self.assertNotIn(correction, str(payload))
                if role == "final_evaluator":
                    self.assertEqual(set(fields), {"feedback","reason","plan","label"})
                    self.assertEqual(payload["최초 판정 근거"], "수량 불일치")
                    line_id = payload["응대 시 주문 상태"]["cart"][0]["line_id"]
                    return {"feedback":correction, "reason":"주문 상태에서 확인한 수량을 수정할 수 있습니다.",
                            "plan":{"actions":[{"type":"set_cart_quantity","line_id":line_id,"quantity":1}],
                                    "customer_reply":None}, "label":"수량_변경"}
                self.assertEqual(set(fields), {"verdict","certain","reason"})
                if run_id == str(rid):
                    return {"verdict":"실패", "certain":True, "reason":"수량 불일치"}
                return {"verdict":"통과" if pass_retry else "실패", "certain":True, "reason":"실행 결과를 확인했습니다."}

            from backend.app.review_feedback import read_approved
            with batch_meter.billed_job(job["id"]), patch.object(planner,"decide_order",side_effect=order) as actor, patch.object(review,"agent",side_effect=judge):
                result = review.execute_case(review.Execution(id=rid, kind="quantity", text=text),spec_override=spec,bulk=True)
            self.assertEqual(actor.call_count, 1)
            self.assertEqual(result["status"], "실패")
            self.assertEqual(result["auto_retry"]["status"], "통과" if pass_retry else "실패")
            self.assertEqual(automatic.latest()["job"]["spent"], 4 * batch_meter.price_nanodollars("gpt-6.2-sol", 100, 20, 0))
            with closing(review.db()) as con, con:
                con.execute("UPDATE auto_jobs SET state='완료' WHERE id=?", (job["id"],))
            approved = [sample for sample in read_approved() if sample["text"] == text]
            pending = review.dashboard("평가 대기")["runs"]
            if pass_retry:
                self.assertEqual(approved[0]["guidance"], correction)
                self.assertEqual(approved[0]["expected"]["cart"][0]["quantity"], 1)
                self.assertEqual(pending, [])
            else:
                self.assertEqual(approved, [])
                self.assertEqual([row["id"] for row in pending], [str(rid)])
                self.assertEqual(pending[0]["auto_retry"]["status"], "실패")
                self.assertEqual(pending[0]["attention"]["label"], "재평가 실패")

    def test_attention_queue_separates_ambiguity_unsafe_correction_and_execution_error(self):
        from urllib.error import URLError

        items = review.get_menus()["items"]
        labels = {
            "ambiguous": "판단 보류",
            "human": "교정 보류",
            "provider_error": "피드백 생성 실패",
            "execution_error": "교정 실행 실패",
        }
        for scenario, label in labels.items():
            with self.subTest(scenario=scenario):
                rid = uuid4()
                spec = review.case_spec("quantity", items)

                def actor(turn):
                    return {"source":"openai", "actions":[], "customer_reply":"어떤 도움이 필요하세요?"}

                def agent(run_id, role, instructions, payload, fields, **kwargs):
                    if role == "supervisor":
                        self.assertNotIn("feedback", fields)
                        return {"verdict":"검토" if scenario == "ambiguous" else "실패",
                                "certain":scenario != "ambiguous", "reason":"사례 확인"}
                    self.assertEqual(role, "final_evaluator")
                    if scenario == "provider_error":
                        raise URLError("temporary")
                    return {"feedback":None if scenario == "human" else "수량을 한 잔으로 줄이세요.",
                            "reason":"주문 상태를 확인하세요.", "label":"수량_변경",
                            "plan":{"actions":[{"type":"set_cart_quantity","line_id":"missing","quantity":1}],
                                    "customer_reply":None}}

                with patch.object(review,"assistant_turn",side_effect=actor), patch.object(review,"agent",side_effect=agent) as ai:
                    review.execute_case(review.Execution(id=rid,kind="quantity",text="한 잔만 남겨주세요 " + scenario),spec_override=spec)
                rows = {row["id"]:row for row in review.dashboard("평가 대기")["runs"]}
                row = rows[str(rid)]
                self.assertEqual(row["attention"]["label"], label)
                self.assertEqual(ai.call_count, 1 if scenario == "ambiguous" else 2)
                if scenario == "execution_error":
                    self.assertEqual(row["detail"]["suggested_feedback"], "수량을 한 잔으로 줄이세요.")
                    self.assertNotIn("auto_retry", row)
                else:
                    self.assertNotIn("auto_retry", row)

    def test_saved_failure_generates_feedback_without_repeating_original_action(self):
        items = review.get_menus()["items"]
        spec = review.case_spec("quantity", items)
        text = "아까 주문한 거 한 잔만 남겨 주오."
        prepared = review.replay(items, spec["initial"], text)
        detail = {**spec, "before":prepared["before"], "after":prepared["before"],
                  "message":"직원에게 문의해 주세요.", "actions":[]}
        original = uuid4()
        with closing(review.db()) as con, con:
            con.execute("INSERT INTO kiosk_runs(id,kind,text,status,detail) VALUES (?,?,?,?,?)",
                        (str(original),"quantity",text,"실패",review.encode(detail)))

        def agent(run_id, role, instructions, payload, fields, **kwargs):
            if role == "final_evaluator":
                self.assertEqual(payload["실제"]["message"], detail["message"])
                line_id = payload["응대 시 주문 상태"]["cart"][0]["line_id"]
                return {"feedback":"현재 커피 수량을 최종 한 잔으로 바꾸세요.", "reason":"주문 상태로 확인했습니다.",
                        "plan":{"actions":[{"type":"set_cart_quantity","line_id":line_id,"quantity":1}],
                                "customer_reply":None}, "label":"수량_변경"}
            return {"verdict":"실패", "certain":True, "reason":"재실행 응대 문구가 요청과 다릅니다."}

        with patch.object(review,"agent",side_effect=agent), patch.object(review,"assistant_turn",return_value={"source":"unavailable"}) as actor:
            result = review.execute(review.Execution(id=uuid4(),kind=review.OPEN_KIND,parent=original,evaluate_saved=True))
        actor.assert_not_called()
        pending = review.dashboard("평가 대기")["runs"]
        self.assertEqual([row["id"] for row in pending], [result["id"]])
        row = pending[0]
        self.assertEqual(row["stage_times"]["action"]["basis"], "reused")
        self.assertEqual(row["detail"]["suggested_feedback"], "현재 커피 수량을 최종 한 잔으로 바꾸세요.")
        self.assertEqual(row["attention"]["label"], "재평가 실패")

    def test_final_evaluator_does_not_accept_a_repeated_verdict_as_correction(self):
        detail = {"reason": "수량이 반영되지 않았습니다.", "mismatch": ["cart"]}
        with patch.object(review, "agent", return_value={"feedback": "수량이 반영되지 않았습니다", "reason": "실패"}):
            review.request_final_feedback(str(uuid4()), detail, {}, [], {"turn":{"categories":["전체"]}}, "어떻게 해요?")
        self.assertNotIn("suggested_feedback", detail)
        self.assertEqual(detail["followup"]["label"], "교정 보류")

    def test_legacy_usage_database_keeps_receipts_and_records_final_evaluator(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy-receipts-test.sqlite3"
            with closing(sqlite3.connect(path)) as con, con:
                con.executescript("""CREATE TABLE review_gpt_usage(
                    response_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('question_generator','action_generator','supervisor')),
                    input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER, recorded_at TEXT);
                    INSERT INTO review_gpt_usage VALUES ('old','previous','supervisor',3,2,5,'2026-11-26 10:00:00');
                    CREATE TABLE review_gpt_prices(response_id TEXT PRIMARY KEY, model TEXT, cached_input INTEGER, nanodollars INTEGER);
                    INSERT INTO review_gpt_prices VALUES ('old','gpt-6.2-sol',0,26000);""")
            with patch.object(store, "DB_PATH", path):
                for _ in range(2):
                    review.meter("retry", "final_evaluator", {"id":"new","model":"gpt-6.2-sol",
                                 "usage":{"input_tokens":4,"output_tokens":2,"total_tokens":6}})
                with closing(review.db()) as con:
                    rows = con.execute("""SELECT u.role,u.total_tokens,p.nanodollars FROM review_gpt_usage u
                        JOIN review_gpt_prices p USING(response_id) ORDER BY u.role""").fetchall()
                    backup = con.execute("SELECT total_tokens FROM review_gpt_usage_legacy WHERE response_id='old'").fetchone()
        self.assertEqual([tuple(row) for row in rows], [("final_evaluator",6,28000),("supervisor",5,26000)])
        self.assertEqual(backup[0], 5)

    def test_eight_question_pack_limits_guardrail_cases_and_rejects_drift(self):
        from question_scenarios import make_questions
        rows = ["새 메뉴 뭐 있어요?", "포장으로 바꿔주세요.", "이전 버튼 어디예요?", "라떼 가격이 얼마예요?",
                "아까 담은 거 읽어 주세요.", "화장실 어딥니꺼?", "빨대는 어디 있어요?", "내일 비 오나요?"]
        items = review.get_menus()["items"]
        for misaligned in (False, True):
            def agent(run_id, role, instructions, payload, fields, **kwargs):
                receipt = {"response_id": "test", "model": "offline"}
                if "utterances" in fields:
                    self.assertEqual(payload["발화별 범위"], ["cafe"] * 7 + ["guardrail"])
                    topics = payload["발화별 유형"]
                    self.assertEqual(len(set(topics[:7])), 7)
                    self.assertEqual(topics[7], "범위 밖")
                    utterances = [dict(situation="카페에서 하는 말", text=text) for text in rows]
                    if misaligned:
                        utterances[0]["text"] = "내일 버스는 몇 시에 와요?"
                    return {"utterances":utterances, "generation_receipt":receipt}
                self.assertNotIn("발화별 범위", payload)
                unrelated = {8, 1} if misaligned else {8}
                return {"annotations":[{"number":i, "rubric":"주문 상태를 유지합니다.",
                        "scope":"guardrail" if i in unrelated else "cafe", "preserve_state":True,
                        "label":"기타", "initial":[], "expected":[]} for i in range(1, 9)], "generation_receipt":receipt}

            generated = make_questions(agent, "test", items, 8)
            scopes = [entry["spec"]["generation"]["scope"] for entry in generated]
            self.assertTrue(all(entry["spec"]["generation"]["topic"] for entry in generated))
            self.assertEqual(scopes, ["cafe"] * 6 if misaligned else ["cafe"] * 7 + ["guardrail"])
            self.assertEqual([entry["text"] for entry in generated], rows[1:7] if misaligned else rows)

    def test_question_prompt_receives_orderable_menu_names_and_public_store_topics(self):
        from backend.app.assistant_evidence import OrderEvidence

        menu = [
            {"id":"ready", "name":"카페라떼", "price":3000, "categories":["커피"]},
            {"id":"unavailable", "name":"미정 메뉴", "price":None, "categories":["커피"]},
        ]
        store_profile = {"demo":True, "facts":[
            {"id":"umbrella_stand.location", "value":"정문 옆 바구니", "topic":"우산꽂이 위치", "customer_visible":True},
            {"id":"restroom.passcode", "value":"demo-value", "topic":"화장실 이용 비밀번호", "customer_visible":True},
            {"id":"internal", "value":"internal-value", "topic":"직원 전용 정보", "customer_visible":False},
        ]}
        repository = OrderEvidence([], [], store_profile)
        receipt = {"response_id":"test","model":"offline"}

        def agent(run_id, role, instructions, payload, fields, **kwargs):
            self.assertEqual(payload["공개 매장 안내 항목"], ["우산꽂이 위치","화장실 이용 비밀번호"])
            self.assertNotIn("demo-value", str(payload))
            self.assertNotIn("internal-value", str(payload))
            if "utterances" in fields:
                self.assertEqual(payload["등록 메뉴 요약"], {"커피":["카페라떼"]})
                return {"utterances":[{"situation":"비가 오는 날 카페 방문", "text":"우산은 어디에 두나요?"}],
                        "generation_receipt":receipt}
            return {"annotations":[{"number":1,"rubric":"등록된 우산꽂이 위치를 안내합니다.","scope":"cafe",
                                     "preserve_state":True,"label":"기타","initial":[],"expected":[]}],
                    "generation_receipt":receipt}

        with patch.object(OrderEvidence,"from_storage",return_value=repository), patch.object(review,"agent",side_effect=agent):
            rows = review.generate_questions("test",menu,1)
        self.assertEqual(rows[0]["text"], "우산은 어디에 두나요?")

    def test_invalid_annotation_cannot_be_routed(self):
        from question_scenarios import make_questions
        items = review.get_menus()["items"]
        receipt = {"response_id":"test","model":"offline"}
        draft = {"situation":"끌리는 이야기를 하는 손님","text":"어제 꿈이 생각나네"}
        annotation = {"rubric":"짧게 응대","label":"기타","scope":"cafe","preserve_state":True,"initial":[],"expected":[]}
        fixtures = [
            [dict(annotation,number=1),dict(annotation,number=1)],
            [dict(annotation,number=1,expected=[{"menu":1,"quantity":1,"options":[]}])],
        ]
        for rows in fixtures:
            with self.subTest(rows=rows):
                responses = iter([{"utterances":[draft]*len(rows)}, {"annotations":rows}])
                def agent(*args, **kwargs):
                    return {**next(responses),"generation_receipt":receipt}
                with self.assertRaises(ValueError):
                    make_questions(agent,"test",items,len(rows))

    def test_cost_cap_and_interrupted_receipt(self):
        job=automatic.start(automatic.Job(target=20000,budget_cents=1))["job"]
        body={"model":"gpt-5.4","max_output_tokens":1000}
        with batch_meter.billed_job(job["id"]), self.assertRaises(RuntimeError):
            batch_meter.reserve(body)
        self.assertEqual(automatic.latest()["job"]["state"],"예산 한도")
        job=automatic.start(automatic.Job(target=20000,budget_cents=100))["job"]
        with batch_meter.billed_job(job["id"]):
            batch_meter.reserve(body)
        automatic.initialize()
        self.assertEqual(automatic.latest()["job"]["state"],"중단 기록 확인")
        automatic.settle_unknown(job["id"])
        self.assertGreater(automatic.latest()["job"]["spent"],0)
        self.assertEqual(automatic.latest()["job"]["reserved"],0)

    def test_repeats_do_not_reach_action_agent(self):
        with closing(review.db()) as con, con:
            review_row = ("07000000-d42a-4e58-8821-26e156586327", 2, 1_000_000_000, "실행 중")
            entry = {"kind":"staff","text":"포크 좀 갖다 주실래요 부탁해요","seed":1}
            con.execute("INSERT INTO auto_jobs(id,target,budget,state,queued) VALUES (?,?,?,?,?)",
                        (*review_row,json.dumps([entry,entry])))
        def execute(body, **kwargs):
            with closing(review.db()) as con, con:
                con.execute("INSERT INTO kiosk_runs(id,kind,text,status,detail) VALUES (?,?,?,'실패','{}')",
                            (str(body.id),body.kind,body.text))
        with patch.object(review,"execute_case",side_effect=execute) as action:
            for _ in range(2):
                with closing(review.db()) as con:
                    row=con.execute("SELECT * FROM auto_jobs").fetchone()
                automatic.process(row, review.get_menus()["items"])
        self.assertEqual(action.call_count,1)
        self.assertEqual(automatic.latest()["job"]["duplicates"],1)

    def test_pack_training_uses_catalog_case_and_deduplicated_options(self):
        from backend.app import assistant_turn as actor
        from run_cases import varied_case
        items = review.get_menus()["items"]
        spec = varied_case("add",items,46)
        target = spec["expected"]["cart"][0]
        text = spec["example"]+" 제 것도 그렇게 부탁해요"
        def model(key,payload):
            for item,row in zip(items,payload["menus"]):
                source = [c["id"] for g in item.get("option_groups",[]) for c in g["choices"]]
                self.assertEqual(list(payload["option_sets"][row[3]]),source)
            return {"actions":[{"type":"add_items","items":[{"menu_id":target["id"],"quantity":target["quantity"],"option_ids":[]}]}],
                    "customer_reply":None}
        with patch.object(actor,"decide_order",side_effect=model), patch.object(review,"agent",
                    return_value={"verdict":"통과","certain":True,"reason":"일치"}):
            review.execute_case(review.Execution(id=uuid4(),kind="add",text=text),spec_override=spec,bulk=True)
        self.assertEqual(review.dashboard()["runs"][0]["disposition"],"자동 승인")
        self.assertIsNone(review.dashboard()["model"])
        automatic.train_pending(1)
        self.assertEqual(review.dashboard()["model"]["approved"],1)
