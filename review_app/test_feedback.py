import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import store
import run_review as review
from backend.app import assistant_turn as planner
from backend.app.review_feedback import feedback_scope, read_approved
import comparisons
from holdout import CASES


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory)/"test.sqlite3"
        self.enterContext(patch.object(store,"DB_PATH",path))
        self.enterContext(patch.dict(os.environ,CAIFE_REVIEW_DB=str(path),OPENAI_API_KEY="test-key"))
        self.items=review.get_menus()["items"]
        self.rid=uuid4()
        self.spec=review.case_spec("quantity",self.items)
        self.text="두 잔 담겼는데 한 잔만 해 주오"
        self.prepared=review.replay(self.items,self.spec["initial"],self.text)
        with closing(review.db()) as con,con:
            con.execute("INSERT INTO kiosk_runs(id,kind,text,status,detail) VALUES (?,?,?,?,?)",
                        (str(self.rid),"quantity",self.text,"실패",review.encode({**self.spec,"before":self.prepared["before"]})))

    def test_approval_changes_next_production_input_and_blind_pair(self):
        requests=[]
        def decide(key,payload):
            requests.append(payload)
            corrected=bool(payload.get("approved_examples"))
            return {"actions":[{"type":"set_cart_quantity","line_id":payload["state"]["cart"][0]["line_id"],
                                "quantity":1 if corrected else 3}],"customer_reply":None}
        with patch.object(planner,"decide_order",side_effect=decide), patch.object(review,"agent",return_value={"verdict":"통과","reason":"검증"}):
            turn=review.OrderAssistantTurn.model_validate(self.prepared["turn"])
            planner.assistant_turn(turn)
            self.assertNotIn("approved_examples",requests[-1])
            review.approve(self.rid,review.Approval(kind="quantity",quantity=1,feedback="더하는 요청과 최종 수량 변경을 구분하세요."))
            planner.assistant_turn(turn)
            example=requests[-1]["approved_examples"][0]
            self.assertEqual(example["expected"]["cart"][0]["quantity"],1)
            self.assertIn("최종 수량",example["guidance"])
            report_id=uuid4()
            comparisons.compare(comparisons.Request(id=report_id,case="quantity"))
            report=comparisons.comparisons()["reports"][0]
            row=report["results"][0]
            self.assertEqual([row["before"]["status"],row["after"]["status"]],["실패","통과"])
            self.assertEqual(row["after"]["used"],[str(self.rid)])
            self.assertEqual(requests[-1]["state"],requests[-2]["state"])
            self.assertNotIn("approved_examples",requests[-2])
            self.assertNotEqual(requests[-1]["transcript"],example["text"])
            self.assertEqual(len(read_approved()),1)
            count=len(requests)
            comparisons.compare(comparisons.Request(id=report_id,case="quantity"))
            self.assertEqual(len(requests),count)

    def test_holdout_is_never_approved(self):
        from fastapi import HTTPException
        with closing(review.db()) as con,con:
            con.execute("UPDATE kiosk_runs SET text=? WHERE id=?",(CASES["quantity"][1],str(self.rid)))
        with self.assertRaises(HTTPException):
            review.approve(self.rid,review.Approval(kind="quantity"))
        self.assertEqual(read_approved(),[])
