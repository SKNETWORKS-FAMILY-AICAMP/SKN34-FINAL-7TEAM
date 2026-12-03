import os
import unittest
from unittest.mock import patch
from urllib.error import URLError

from app import review_feedback
from app.vector_client import embedding_text, feedback_revision, feedback_scores


class VectorFeedbackTests(unittest.TestCase):
    def test_backend_rejects_deleted_or_replaced_vector_hits(self):
        current = {"id": "kept", "text": "지금 승인된 질문"}
        updated = {"id": "changed", "text": "새 버전"}
        response = {"hits": [
            {"id": "kept", "revision": feedback_revision(current), "score": .9},
            {"id": "changed", "revision": "old", "score": .8},
            {"id": "deleted", "revision": "old", "score": .7},
        ]}
        with patch.dict(os.environ, CAIFE_VECTOR_SEARCH_URL="http://vector-index:8090"):
            with patch("app.vector_client.request_json", return_value=response):
                self.assertEqual(feedback_scores("질문", [current, updated]), {"kept": .9})

    def test_dense_hit_can_match_a_different_expression_and_snapshot_remains_blind(self):
        row = {"id": "one", "text": "아이스 아메리카노 하나요", "authority": "human"}
        with patch.object(review_feedback, "read_approved", return_value=[row]), patch.object(
            review_feedback, "feedback_scores", return_value={"one": .8}
        ) as scores:
            selected = review_feedback.select_examples("아아 두 잔 주세요", {"cart": []}, [])
            self.assertEqual([entry["text"] for entry in selected], [row["text"]])
            with review_feedback.feedback_scope([]):
                self.assertEqual(review_feedback.select_examples("아아 두 잔 주세요", {"cart": []}, []), [])
            self.assertEqual(scores.call_count, 1)

    def test_dense_score_without_any_shared_evidence_cannot_outrank_supported_case(self):
        hub = {"id": "hub", "text": "이번 주 토요일 부산행 기차표 두 장 예매해 줄래요?"}
        match = {"id": "match", "text": "라떼 한 잔 취소해 주세요"}
        with patch.object(review_feedback, "read_approved", return_value=[hub, match]), patch.object(
            review_feedback, "feedback_scores", return_value={"hub": .95, "match": .7}
        ):
            hits = review_feedback.select_examples("라떼 한 잔 빼 주세요", {"cart": []}, [])
        self.assertEqual(hits[0]["text"], match["text"])
        with patch.object(review_feedback, "read_approved", return_value=[hub, match]), patch.object(
            review_feedback, "feedback_scores", return_value={"hub": .95, "match": .7}
        ), patch.object(review_feedback, "UNSUPPORTED_DENSE_WEIGHT", 0):
            hits = review_feedback.select_examples("라떼 한 잔 빼 주세요", {"cart": []}, [])
        self.assertEqual([h["text"] for h in hits], [match["text"]])

    def test_unavailable_vector_service_preserves_lexical_search(self):
        row = {"id": "one", "text": "커피 보여 줘요"}
        with patch.object(review_feedback, "read_approved", return_value=[row]), patch.object(
            review_feedback, "feedback_scores", side_effect=URLError("offline")
        ):
            hits = review_feedback.select_examples("커피 보여 줘요", {"cart": []}, [])
        self.assertEqual(hits, [{"text": row["text"]}])

    def test_embedding_expands_common_menu_abbreviation_only(self):
        self.assertEqual(embedding_text("아아 두 잔"), "아이스 아메리카노 두 잔")
        self.assertEqual(embedding_text("디카페인 아메리카노"), "디카페인 아메리카노")


class OrderRequestSettingsTests(unittest.TestCase):
    def test_reasoning_override_and_prompt_cache_key(self):
        from app import openai_order
        from app.provider_usage import guard_requests
        bodies = []

        def stop(body):
            bodies.append(body)
            raise ValueError("stop")

        with patch.dict(os.environ, CAIFE_OPENAI_ORDER_MODEL="gpt-6.2-sol"), guard_requests(stop):
            for effort in (None, "low"):
                with openai_order.reasoning_effort(effort), self.assertRaises(ValueError):
                    openai_order.decide_order("key", {})
        self.assertEqual([b["reasoning"]["effort"] for b in bodies], ["medium", "low"])
        self.assertEqual({b["prompt_cache_key"] for b in bodies}, {openai_order.PROMPT_CACHE_KEY})


if __name__ == "__main__":
    unittest.main()


def test_english_reply_fits_plan_limit():
    from app.openai_order import OrderPlan
    reply = ("The Mozzarella Basil Chicken Sandwich does not contain nuts according to its listed allergens "
             "(egg, milk, soy, wheat, tomato, chicken). Cross-contact can't be ruled out, so please ask staff "
             "if you have a severe nut allergy before you pay for your order today.")
    assert len(reply) > 240
    assert OrderPlan.model_validate({"actions": [], "customer_reply": reply}).customer_reply == reply


def test_human_answer_supersedes_similar_auto_examples():
    state = {"cart": [], "phase": "menu"}
    rows = [
        {"id": "auto", "text": "옆 건물 관리실에 전화해 줄 수 있어요?", "intent": None, "reply": "관리실에 직접 연락해 주세요."},
        {"id": "human", "text": "옆 건물 관리실에 전화 좀 해 줄래요?", "authority": "human", "reply": "카페 주문과 매장 이용만 도와드릴 수 있어요."},
        {"id": "other", "text": "아이스 아메리카노 두 잔이요", "intent": "주문_추가"},
    ]
    with patch.object(review_feedback, "feedback_scores", return_value={}), \
            review_feedback.feedback_scope(examples=rows) as used:
        review_feedback.select_examples("옆 건물 관리실에 전화해 주실 수 있나요?", state, [])
    assert "human" in used and "auto" not in used
