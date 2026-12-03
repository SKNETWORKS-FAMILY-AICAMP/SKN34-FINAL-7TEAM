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
        self.enterContext(patch.dict(os.environ,CAIFE_REVIEW_DB=str(path),OPENAI_API_KEY="test-key",CAIFE_SIMILAR_REEVAL="0"))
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

    def test_growth_curve_and_speed_variants_report_every_condition(self):
        from backend.app.openai_order import order_effort
        seen=[]
        def decide(key,payload):
            seen.append((order_effort(),len(payload.get("approved_examples",[]))))
            corrected=bool(payload.get("approved_examples"))
            return {"actions":[{"type":"set_cart_quantity","line_id":payload["state"]["cart"][0]["line_id"],
                                "quantity":1 if corrected else 3}],"customer_reply":None}
        with patch.object(planner,"decide_order",side_effect=decide), patch.object(review,"agent",return_value={"verdict":"통과","reason":"검증"}):
            review.approve(self.rid,review.Approval(kind="quantity",quantity=1,feedback="최종 수량으로 바꾸세요."))
            comparisons.compare(comparisons.Request(id=uuid4(),case="quantity",sizes=[0,100]))
            report=comparisons.comparisons()["reports"][0]
            self.assertEqual([a["key"] for a in report["arms"]],["n0","n1"])
            self.assertEqual([report["summary"][k]["state_match"] for k in ("n0","n1")],[0,1])
            self.assertIsNotNone(report["summary"]["n1"]["p95_ms"])
            seen.clear()
            comparisons.compare(comparisons.Request(id=uuid4(),case="quantity",variants=True))
            report=comparisons.comparisons()["reports"][0]
            self.assertEqual(len(report["arms"]),4)
            self.assertEqual(sorted(seen),[("low",1),("low",1),("medium",1),("medium",1)])
            self.assertTrue(all(report["summary"][a["key"]]["state_match"]==1 for a in report["arms"]))

    def test_rag_curve_runs_every_hundred_and_backfills_points(self):
        import rag_curve
        def decide(key,payload):
            if not payload["state"]["cart"]:
                return {"actions":[],"customer_reply":"무엇을 도와드릴까요?"}
            corrected=bool(payload.get("approved_examples"))
            return {"actions":[{"type":"set_cart_quantity","line_id":payload["state"]["cart"][0]["line_id"],
                                "quantity":1 if corrected else 3}],"customer_reply":None}
        with patch.object(planner,"decide_order",side_effect=decide), patch.object(review,"agent",return_value={"verdict":"통과","reason":"검증"}):
            review.approve(self.rid,review.Approval(kind="quantity",quantity=1,feedback="최종 수량으로 바꾸세요."))
            self.assertIsNone(rag_curve.due())
            with patch.object(rag_curve,"STEP",1):
                self.assertEqual(rag_curve.due(),1)
                rag_curve.lock.acquire()
                rag_curve.run_job([0,1],"backfill"); self.assertEqual(rag_curve.state["error"],"")
                self.assertIsNone(rag_curve.due())
            curve=rag_curve.curve()
            self.assertEqual([p["approved"] for p in curve["points"]],[0,1])
            quantity=[r for r in curve["points"][1]["results"] if r["key"]=="quantity"][0]
            self.assertEqual(quantity["run"]["status"],"통과")
            self.assertTrue(all(p["summary"]["completed"]==len(CASES) for p in curve["points"]))
            self.assertFalse(any(r["id"].startswith("curve:") for r in comparisons.comparisons()["reports"]))
            self.assertTrue(rag_curve.lock.acquire(blocking=False)); rag_curve.lock.release()
            with closing(review.db()) as con,con:
                con.execute("UPDATE kiosk_runs SET status='통과',detail=? WHERE id=?",(review.encode({"mismatch":[]}),str(self.rid)))
            batch=rag_curve.batches(1)
            self.assertEqual((batch["total"],batch["batches"][0]["passed"],batch["batches"][0]["state_match"]),(1,1,1))
            self.assertIn("median_ms", batch["batches"][0])
            self.assertIn("topics", batch)
            self.assertEqual(batch["events"], [])
            self.assertIn("p25_ms", batch["batches"][0])
            self.assertEqual([e["at"] for e in rag_curve.events()], [e["at"] for e in rag_curve.DEFAULT_EVENTS])
            added = rag_curve.add_event("평가 기준 보완", "응대")
            self.assertIn({"at": 2, "kind": "응대", "label": "평가 기준 보완"}, added)
            rag_curve.add_event("사례 정리", "응대")
            self.assertEqual([e["label"] for e in rag_curve.events() if e["at"] == 2], ["평가 기준 보완 · 사례 정리"])
            self.assertEqual(rag_curve.batches(1)["events"], [])
            rag_curve.add_event("첫 질문부터", "시험", at=1)
            self.assertEqual([e["at"] for e in rag_curve.batches(1)["events"]], [1])
            self.assertNotIn("curve:events", [p.get("id") for p in rag_curve.points()])
            with self.assertRaises(ValueError):
                rag_curve.add_event("", "응대")
            rag_curve.remove_event(0)
            self.assertNotIn(1, [e["at"] for e in rag_curve.events()])

    def test_approval_picks_similar_pending_questions_for_reevaluation(self):
        similar, other = uuid4(), uuid4()
        with closing(review.db()) as con, con:
            for rid, text in ((similar, "두 잔 담겼는데 한 잔만 해 주세요"), (other, "화장실 어디예요")):
                con.execute("INSERT INTO kiosk_runs(id,kind,text,status,detail) VALUES (?,?,?,?,?)",
                            (str(rid), "quantity", text, "검토", review.encode({**self.spec, "before": self.prepared["before"]})))
        self.assertEqual(review.similar_pending(self.rid), [str(similar)])
        with patch.object(review, "execute_case", return_value={"status": "통과"}) as rerun:
            review.reevaluate([str(similar)])
        self.assertEqual(str(rerun.call_args.args[0].parent), str(similar))
        self.assertEqual(review.similar_status(), {"running": False, "total": 1, "done": 1, "passed": 1})
        with patch.object(review, "execute_case", return_value={"status": "통과"}):
            review.reevaluate([str(similar)], str(self.rid), {str(similar): 0.5})
        with closing(review.db()) as con:
            link = json.loads(con.execute("SELECT detail FROM kiosk_runs WHERE id=?", (str(similar),)).fetchone()[0])["similar_link"]
            back = json.loads(con.execute("SELECT detail FROM kiosk_runs WHERE id=?", (str(self.rid),)).fetchone()[0])["similar_reevaluated"]
        self.assertEqual((link["source"], link["status"], link["score"]), (str(self.rid), "통과", 0.5))
        self.assertEqual([(x["id"], x["status"]) for x in back], [(str(similar), "통과")])
        listed = review.dashboard(view="평가 대기", result="유사 재평가")["runs"]
        self.assertTrue({r["id"] for r in listed} <= {str(similar), str(self.rid)})

    def test_exclude_examples_removes_approved_case_from_rag(self):
        with patch.object(review,"agent",return_value={"verdict":"통과","reason":"검증"}):
            review.approve(self.rid,review.Approval(kind="quantity",quantity=1,feedback="최종 수량"))
        self.assertEqual(len(read_approved()),1)
        self.assertEqual(review.exclude_examples(review.Exclusion(ids=[self.rid],feedback="외부 해결책 안내"))["removed"],1)
        import rag_curve
        self.assertTrue(any(e["label"]=="학습 제외 1건 (외부 해결책 안내)" for e in rag_curve.events()))
        self.assertEqual(read_approved(),[])
        self.assertEqual(review.exclude_examples(review.Exclusion(ids=[self.rid]))["removed"],0)

    def test_retrieval_curve_is_computed_once_and_served_from_cache(self):
        import rag_curve
        with patch.object(rag_curve, "retrieval", return_value={"table": [{"approved": 100, "hit_at_3": 0.8}]}) as compute:
            first = rag_curve.retrieval_curve()
            second = rag_curve.retrieval_curve()
            self.assertEqual(compute.call_count, 1)
            self.assertEqual(first["table"], second["table"])
            rag_curve.recompute_retrieval()
            self.assertEqual(compute.call_count, 2)
        self.assertTrue(all(p.get("approved") is not None for p in rag_curve.points()))

    def test_supervisor_can_accept_an_ambiguous_but_correct_response_as_is(self):
        line=self.prepared["turn"]["state"]["cart"][0]["line_id"]
        plan={"actions":[{"type":"set_cart_quantity","line_id":line,"quantity":1}],"customer_reply":None,"source":"openai"}
        result=review.replay(self.items,self.spec["initial"],self.text,plan)
        detail={**self.spec,"before":self.prepared["before"],"actions":plan["actions"],"after":result["after"],"message":result["message"]}
        with closing(review.db()) as con,con:
            con.execute("UPDATE kiosk_runs SET status='검토',detail=? WHERE id=?",(review.encode(detail),str(self.rid)))
        review.accept(self.rid,review.Acceptance())
        example=read_approved()[0]
        self.assertEqual((example["authority"],example["expected"]),("human",result["after"]))
        self.assertEqual(example["actions"],plan["actions"])
        history=review.dashboard("평가 기록")["runs"]
        self.assertIn(str(self.rid),[r["id"] for r in history])

    def test_plain_hours_bypasses_gpt_and_preserves_the_cart(self):
        text = "오늘 몇 시까지 문 열어요?"
        prepared = review.replay(self.items, self.spec["initial"], text)
        turn = review.OrderAssistantTurn.model_validate(prepared["turn"])
        with patch.object(planner, "decide_order") as decide, patch.object(planner, "select_examples") as search:
            result = planner.assistant_turn(turn)
        decide.assert_not_called()
        search.assert_not_called()
        self.assertEqual(result["source"], "local_information")
        self.assertIn("오후 9시까지", result["customer_reply"])
        after = review.replay(self.items, self.spec["initial"], text, result)
        self.assertEqual(after["after"], prepared["before"])

    def test_scoped_menu_includes_temperature_variants_and_cart(self):
        text = "뜨겁게 해 주시고요, 아이스 카페라떼 한 잔이요."
        prepared = review.replay(self.items, self.spec["initial"], text)
        turn = review.OrderAssistantTurn.model_validate(prepared["turn"])
        with patch.object(planner, "decide_order", return_value={"actions": [], "customer_reply": "확인해 드릴게요."}) as decide:
            planner.assistant_turn(turn)
        payload = decide.call_args.args[1]
        self.assertTrue(payload["menu_selection_is_limited"])
        self.assertEqual({row[2] for row in payload["menus"] if row[1] == "카페라떼"}, {"HOT", "ICE"})
        self.assertIn(self.spec["initial"][0]["id"], {row[0] for row in payload["menus"]})
        self.assertLess(len(payload["menus"]), len(self.items))

    def test_combined_and_open_menu_requests_still_use_gpt_with_full_catalog(self):
        plan = {"actions": [], "customer_reply": "확인해 드릴게요."}
        for text in (
            "오늘 몇 시까지 문 열어요? 그리고 아이스 카페라떼 한 잔 주세요.",
            "아메리카노 말고 다른 커피 추천해 주세요.",
            "아이스 카페라떼 한 잔이랑 피치티 한 잔 담아 주세요.",
            "이거 말고 포장할 다른 메뉴 보여 주세요.",
            "몇 시에?",
        ):
            with self.subTest(text=text), patch.object(planner, "decide_order", return_value=plan) as decide:
                prepared = review.replay(self.items, self.spec["initial"], text)
                turn = review.OrderAssistantTurn.model_validate(prepared["turn"])
                result = planner.assistant_turn(turn)
                self.assertEqual(result["source"], "openai")
                self.assertEqual(len(decide.call_args.args[1]["menus"]), len(self.items))

    def test_holdout_is_never_approved(self):
        from fastapi import HTTPException
        with closing(review.db()) as con,con:
            con.execute("UPDATE kiosk_runs SET text=? WHERE id=?",(CASES["quantity"][1],str(self.rid)))
        with self.assertRaises(HTTPException):
            review.approve(self.rid,review.Approval(kind="quantity"))
        self.assertEqual(read_approved(),[])

    def test_written_final_replaces_wrong_state_and_reaches_the_next_order(self):
        feedback = "한 잔으로 줄이지 말고 이미 담긴 커피를 총 세 잔으로 변경하세요."
        answer = {"label":"수량_변경","clarification":"","plan":{"customer_reply":None,"actions":[
            {"type":"set_cart_quantity","line_id":self.prepared["turn"]["state"]["cart"][0]["line_id"],"quantity":3}]}}
        with patch.object(review, "agent", return_value=answer) as interpreter:
            body = review.FinalAnswer(feedback=feedback)
            result = review.submit_final(self.rid, body)
            repeat = review.submit_final(self.rid, body)
            self.assertEqual(interpreter.call_count, 1)
            self.assertEqual(result, repeat)
        sample = result["example"]
        self.assertEqual((sample["authority"], sample["guidance"], sample["intent"]), ("human", feedback, "수량_변경"))
        self.assertEqual(sample["expected"]["cart"][0]["quantity"], 3)
        self.assertEqual(sample["actions"], answer["plan"]["actions"])
        self.assertTrue(sample["reply"])
        self.assertEqual(json.loads(review.download_run_examples().body), sample)
        self.assertTrue(review.download_model(result["model_id"]).body)
        with patch.object(planner, "decide_order", return_value=answer["plan"]) as next_order:
            planner.assistant_turn(review.OrderAssistantTurn.model_validate(self.prepared["turn"]))
            used = next_order.call_args.args[1]["approved_examples"][0]
            self.assertEqual(used["expected"], sample["expected"])
            self.assertEqual(used["guidance"], feedback)
            with patch.object(review, "agent", return_value={"verdict":"통과","certain":True,"reason":"세 잔으로 변경"}) as judge:
                review.execute(review.Execution(id=uuid4(),parent=self.rid,kind="quantity"))
            self.assertEqual(judge.call_args.args[3]["감독 확정 정답"]["guidance"], feedback)
        self.assertEqual(review.dashboard()["runs"][0]["status"], "통과")
        self.assertEqual(len(read_approved()), 1)
        history = review.dashboard("평가 기록", result="내 평가")["runs"]
        self.assertEqual(history[0]["reviews"][0]["feedback"], feedback)
        self.assertEqual(review.dashboard("평가 대기")["runs"], [])

    def test_final_feedback_is_published_only_after_passing_reevaluation(self):
        feedback = "장바구니에 남길 최종 수량을 세 잔으로 변경하세요."
        def plan(quantity):
            action = {"type":"set_cart_quantity","line_id":self.prepared["turn"]["state"]["cart"][0]["line_id"],"quantity":quantity}
            return {"actions":[action],"customer_reply":None}
        verdict = "실패"
        def agent(run_id, role, instructions, payload, fields, **kwargs):
            if run_id.startswith("final:"):
                return {"plan":plan(3),"label":"수량_변경","clarification":""}
            self.assertEqual(payload["감독 확정 정답"]["guidance"],feedback)
            self.assertEqual(payload["실제"]["after"]["cart"][0]["quantity"],3)
            return {"verdict":verdict,"certain":True,"reason":"검증"}
        body = review.FinalAnswer(feedback=feedback)
        with patch.object(review,"agent",side_effect=agent), patch.object(planner,"decide_order",return_value=plan(1)) as actor:
            failed = review.submit_final_and_evaluate(self.rid,body)
            actor.assert_not_called()
        self.assertEqual(failed["reevaluation"]["status"],"실패")
        self.assertFalse(failed["published"])
        self.assertEqual(read_approved(), [])
        pending = review.dashboard("내 검토 대기")["runs"]
        self.assertEqual([run["id"] for run in pending], [str(self.rid)])
        self.assertEqual(pending[0]["human_retry"]["id"], failed["reevaluation"]["id"])

        verdict = "통과"
        with patch.object(review,"agent",side_effect=agent) as judge, patch.object(planner,"decide_order",return_value=plan(3)) as actor:
            result = review.submit_final_and_evaluate(self.rid,body)
            repeat = review.submit_final_and_evaluate(self.rid,body)
            self.assertEqual(judge.call_count,2)
            actor.assert_not_called()
        self.assertEqual(result["reevaluation"]["id"], repeat["reevaluation"]["id"])
        self.assertTrue(result["published"])
        self.assertEqual(result["reevaluation"]["status"],"통과")
        self.assertEqual(review.dashboard("내 검토 대기")["runs"], [])
        self.assertEqual(read_approved()[0]["guidance"],feedback)

    def test_final_review_moves_sibling_attempts_but_not_independent_orders(self):
        sibling, reviewed, separate = [str(uuid4()) for _ in range(3)]
        with closing(review.db()) as con, con:
            con.executemany(
                "INSERT INTO kiosk_runs(id,kind,text,status,detail,parent) VALUES (?,'customer',?,'실패','{}',?)",
                [(sibling,self.text,str(self.rid)),(reviewed,self.text,str(self.rid)),(separate,self.text,None)],
            )
        review.close_pending(reviewed, "평가 완료", "검토 완료")
        self.assertEqual([row["id"] for row in review.dashboard("내 검토 대기")["runs"]], [separate])
        actual = {row["id"] for row in review.dashboard("평가 기록")["runs"]}
        self.assertEqual(actual,{sibling,reviewed,str(self.rid)})

    def test_written_drink_feedback_changes_a_new_order_reply(self):
        text = "애가 마실 건데요, 카페인 없는 건 뭐 있어요?"
        before = review.replay(self.items, [], text)["before"]
        detail = {"initial":[], "before":before, "expected":before}
        with closing(review.db()) as con, con:
            con.execute("UPDATE kiosk_runs SET kind='customer',text=?,detail=? WHERE id=?",
                        (text, review.encode(detail), str(self.rid)))

        def recommendation(payload, name):
            candidate = next(item for item in payload["public_facts"]["caffeine_free_menus"] if item["name"] == name)
            return {"actions":[], "customer_reply":f'카페인 0mg인 {candidate["name"]}가 있어요.'}

        def interpreter(run_id, role, instructions, payload, fields, **kwargs):
            self.assertIn("스무디", payload["감독 의견"])
            return {"plan":recommendation(payload, "블루베리요거트스무디"),"label":"기타","clarification":""}

        def decide(key, payload):
            guidance = [item["guidance"] for item in payload.get("approved_examples", [])]
            name = "블루베리요거트스무디" if any("스무디" in note for note in guidance) else "무카페인 오르조라떼"
            return recommendation(payload, name)

        fresh_text = "우리 손주가 마실 건디 카페인 없는 음료 뭐 있소?"
        fresh = review.replay(self.items, [], fresh_text)
        turn = review.OrderAssistantTurn.model_validate(fresh["turn"])
        with patch.object(planner,"decide_order", side_effect=decide), patch.object(review,"agent", side_effect=interpreter):
            original = planner.assistant_turn(turn)
            saved = review.submit_final(self.rid, review.FinalAnswer(feedback="아이가 마실 거니 카페인 0mg인 스무디를 추천하세요."))
            updated = planner.assistant_turn(turn)
        self.assertIn("무카페인 오르조라떼", original["customer_reply"])
        self.assertIn("블루베리요거트스무디", saved["example"]["reply"])
        self.assertEqual(saved["example"]["authority"], "human")
        outcome = review.replay(self.items, [], fresh_text, updated)
        self.assertIn("블루베리요거트스무디", outcome["message"])
        self.assertEqual(outcome["after"], fresh["before"])

    def test_previous_screen_help_saves_guidance_without_changing_cart(self):
        control = next(control for control in self.prepared["turn"]["state"]["controls"] if control["id"] == "start_home")
        answer = {"actions":[], "customer_reply":f'‘{control["label"]}’ 버튼이에요. {control["description"]}'}
        response = {"plan":answer,"label":"화면_조작","clarification":""}
        with patch.object(review,"agent",return_value=response), patch.object(planner,"decide_order",return_value=answer):
            saved = review.submit_final(self.rid,review.FinalAnswer(feedback="이전 화면으로 가는 버튼을 안내하세요."))
            turn = review.OrderAssistantTurn.model_validate(self.prepared["turn"])
            result = planner.assistant_turn(turn)
        self.assertIn("처음으로", saved["example"]["reply"])
        self.assertIn("지울지 먼저 확인", saved["example"]["reply"])
        actual = review.replay(self.items,self.spec["initial"],self.text,result)
        self.assertEqual(result["planned_actions"],answer["actions"])
        self.assertEqual(actual["message"], saved["example"]["reply"])
        self.assertEqual(actual["after"],self.prepared["before"])

    def test_cart_confirmation_feedback_reads_current_items_without_changes(self):
        text = "지금 디카페인 아메리카노 하나랑 아이스 카페라떼 하나 들어간 거 맞죠?"
        names = ("디카페인 아메리카노", "카페라떼", "유자차")
        initial = [{"id": next(item["id"] for item in self.items
                               if item["name"] == name and item["temperature"] == "ICE"),
                    "quantity": 1} for name in names]
        prepared = review.replay(self.items, initial, text)
        before = prepared["before"]
        plan = {"actions": [], "customer_reply": "아이스 디카페인 아메리카노 1잔, 아이스 카페라떼 1잔 담겨 있어요."}
        with closing(review.db()) as con, con:
            con.execute("UPDATE kiosk_runs SET kind='customer',text=?,detail=? WHERE id=?",
                        (text, review.encode({"before": before, "initial": initial, "expected": before,
                                               "names": {}, "title": "주문 내역 확인", "example": text}), str(self.rid)))

        def respond(_, role, instructions, payload, fields, **kwargs):
            if "plan" in fields:
                return {"plan": plan, "label": "기타", "clarification": ""}
            return {"verdict": "통과", "certain": True, "reason": "주문 내역을 상태 변경 없이 안내하였습니다."}

        feedback = "담긴 두 음료의 메뉴명과 수량, 온도만 확인해 주세요. 화면과 장바구니는 유지하세요."
        with patch.object(review, "agent", side_effect=respond), patch.object(planner, "decide_order", return_value=plan):
            result = review.submit_final_and_evaluate(self.rid, review.FinalAnswer(feedback=feedback))
        self.assertEqual(result["example"]["reply"], "아이스 디카페인 아메리카노 1잔, 아이스 카페라떼 1잔 담겨 있어요.")
        self.assertEqual(result["example"]["expected"], before)
        with closing(review.db()) as con:
            rerun = con.execute("SELECT detail FROM kiosk_runs WHERE id=?", (result["reevaluation"]["id"],)).fetchone()
        self.assertEqual(result["reevaluation"]["status"], "통과", json.loads(rerun["detail"]).get("error"))
        self.assertEqual(read_approved()[0]["guidance"], feedback)

    def test_temperature_feedback_uses_catalog_variants(self):
        text = "유자차는 뜨거운 걸로는 없어요? 차가운 것만 되나 해서요."
        before = review.replay(self.items,[],text)["before"]
        detail = {"before":before,"initial":[],"expected":before}
        with closing(review.db()) as con, con:
            con.execute("UPDATE kiosk_runs SET kind='customer',text=?,detail=? WHERE id=?",
                        (text, review.encode(detail), str(self.rid)))
        reply = {"plan":{"actions":[],"customer_reply":None},
                 "label":"기타","clarification":""}
        feedback = review.FinalAnswer(feedback="등록 메뉴의 따뜻한 버전과 차가운 버전을 안내하세요.")
        from fastapi import HTTPException
        with patch.object(review,"agent",return_value=reply), self.assertRaises(HTTPException):
            review.submit_final(self.rid,feedback)
        self.assertEqual(read_approved(),[])
        def answer_temperature(run_id, role, instructions, payload, fields, **kwargs):
            temperatures = {menu["temperature"] for menu in payload["public_facts"]["matched_menus"] if menu["name"] == "유자차"}
            self.assertTrue({"HOT", "ICE"} <= temperatures)
            return {**reply, "plan": {"actions": [], "customer_reply": "유자차는 따뜻하게도, 차갑게도 주문할 수 있어요."}}

        with patch.object(review, "agent", side_effect=answer_temperature):
            saved = review.submit_final(self.rid,feedback)["example"]
        self.assertIn("따뜻하게도, 차갑게도",saved["reply"])
        self.assertEqual(saved["expected"],before)

    def test_zero_caffeine_reply_uses_registered_drinks(self):
        from backend.app.assistant_evidence import OrderEvidence, local_information_action
        def menu(name, caffeine, group="음료"):
            facts = {"status":"available","unit":"mg","value":caffeine}
            return {"id":name,"name":name,"group":group,"price":2000,
                    "menu_facts":{"nutrition":{"caffeine":facts}}}
        repository = OrderEvidence([menu("디카페인 커피",2),menu("딸기라떼",0),menu("쿠키",0,"푸드")],[],{})
        text = "애가 마실 건데요, 카페인 없는 건 뭐 있어요?"
        action = local_information_action(text,repository.select(text,[],{}),["디카페인"],{})
        self.assertEqual(action["type"],"inform")
        self.assertIn("딸기라떼",action["text"])
        self.assertNotIn("디카페인 커피",action["text"])
        self.assertNotIn("쿠키",action["text"])

    def test_unclear_invalid_and_stale_final_do_not_replace_the_answer(self):
        from fastapi import HTTPException
        unclear = {"plan":None,"clarification":"몇 잔으로 바꿀까요?","label":"기타"}
        bad = {"plan":{"customer_reply":None,"actions":[{"type":"open_checkout"},{"type":"request_cancel"}]},
               "clarification":"","label":"기타"}
        for proposed, status in [(unclear,422),(bad,422)]:
            with patch.object(review,"agent",return_value=proposed), self.assertRaises(HTTPException) as error:
                review.submit_final(self.rid, review.FinalAnswer(feedback="다시 바꿔 주세요."))
            self.assertEqual(error.exception.status_code,status)
            self.assertEqual(read_approved(),[])
        staff = {"plan":{"customer_reply":"포크는 카운터 직원에게 요청해 주세요.","actions":[]},
                 "clarification":"","label":"기타"}
        with patch.object(review,"agent",return_value=staff) as interpreter:
            result = review.submit_final(self.rid, review.FinalAnswer(feedback="장바구니는 그대로 두고 포크는 직원에게 요청하도록 안내하세요."))
            self.assertEqual(result["example"]["expected"]["cart"],self.prepared["before"]["cart"])
            self.assertIn("포크",result["example"]["reply"])
            self.assertIsNone(result["model_id"])
            with self.assertRaises(HTTPException) as stale:
                review.submit_final(self.rid, review.FinalAnswer(feedback="다른 답"))
            self.assertEqual(stale.exception.status_code,409)
            self.assertEqual(interpreter.call_count,1)


class CorrectionFailureReasonTests(unittest.TestCase):
    def test_reason_names_validation_cause(self):
        from fastapi import HTTPException

        class OrderProviderError(Exception):
            pass

        try:
            try:
                raise OrderProviderError("invalid_menu")
            except OrderProviderError as cause:
                raise HTTPException(422, "검증 실패") from cause
        except HTTPException as exc:
            self.assertEqual(review.correction_failure(exc), "OrderProviderError: invalid_menu")
        self.assertEqual(review.correction_failure(ValueError("의도 라벨 오류")), "ValueError: 의도 라벨 오류")
