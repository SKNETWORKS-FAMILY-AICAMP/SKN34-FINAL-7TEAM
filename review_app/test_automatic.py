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
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="offline"))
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
                    self.assertEqual(set(payload), {"질문 수","최근 상황"})
                    return {"utterances":[{"text":text,"situation":"방문 손님"} for text in
                            ("쪼매 쉬었다 가도 됩니꺼","내일 유성우 잘 보일까요","Is there a quiet seat?")],
                            "generation_receipt":{"model":"offline","response_id":"test-pack"}}
                self.assertEqual(payload["확정 발화"][1]["text"],"내일 유성우 잘 보일까요")
                return {"annotations":[{"number":i,"rubric":f"{i}번 기준","preserve_state":True,
                        "label":"기타","initial":[],"expected":[]} for i in (3,1,2)],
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
        unrelated = next(r for r in dashboard["runs"] if r["text"]=="내일 유성우 잘 보일까요")
        self.assertEqual(unrelated["detail"]["rubric"],"2번 기준")
        self.assertEqual(unrelated["detail"]["generation"]["annotation_response_id"],"annotation-pack")
        self.assertTrue(all(r["kind"]=="customer" and r["detail"]["generation"]["response_id"]=="test-pack" for r in dashboard["runs"]))

    def test_invalid_annotation_cannot_be_routed(self):
        from question_scenarios import make_questions
        items = review.get_menus()["items"]
        receipt = {"response_id":"test","model":"offline"}
        draft = {"situation":"끌리는 이야기를 하는 손님","text":"어제 꿈이 생각나네"}
        annotation = {"rubric":"짧게 응대","label":"기타","preserve_state":True,"initial":[],"expected":[]}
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
