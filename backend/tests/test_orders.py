import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app


class OrderApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.menus = root / "menus.json"
        self.db = root / "orders" / "orders.sqlite3"
        self.menus.write_text(json.dumps([
            {"id": "coffee", "name": "커피", "price": 2000},
            {"id": "cake", "name": "케이크", "price": 3500},
            {"id": "unknown", "name": "가격 미확인", "price": None},
        ], ensure_ascii=False), encoding="utf-8")
        environment = patch.dict(os.environ, {
            "CAIFE_MENU_DATA_FILE": str(self.menus), "CAIFE_ORDER_DB_FILE": str(self.db),
            "CAIFE_DATABASE_URL": "",
            "CAIFE_ORDER_DATABASE_URL": "",
        }, clear=False)
        environment.start()
        self.addCleanup(environment.stop)
        self.migration = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        command.upgrade(self.migration, "head")
        self.client = TestClient(app)
        self.order = {"request_id": str(uuid4()), "dining": "포장",
                      "items": [{"menu_id": "coffee", "quantity": 2},
                                {"menu_id": "cake", "quantity": 1}],
                      "supplies": ["straw", "bag"], "payment_method": "card",
                      "expected_total": 7500}

    def count(self):
        if not self.db.exists():
            return 0
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]

    def test_order_is_saved_and_retry_returns_same_unpaid_record(self):
        first = self.client.post("/api/orders", json=self.order)
        self.assertEqual(first.status_code, 200, first.text)
        result = first.json()
        self.assertEqual(result["total"], 7500)
        self.assertEqual(result["items"][0]["unit_price"], 2000)
        self.assertEqual(result["payment_status"], "unpaid")
        self.assertEqual(result["status"], "recorded")
        self.assertEqual(result["dining"], "포장")
        self.assertEqual(result["supplies"], ["straw", "bag"])
        # The stored result is stable even if menu data subsequently changes.
        self.menus.unlink()
        second = self.client.post("/api/orders", json=self.order)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json(), result)
        self.assertEqual(self.count(), 1)

    def test_completed_orders_assign_sequential_numbers_and_reuse_retries(self):
        endpoint = "/api/orders/complete"
        first = self.client.post(endpoint, json=self.order)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["order_number"], "001")
        self.assertEqual(first.json()["payment_status"], "simulated")
        changed = {**self.order, "request_id": str(uuid4()), "payment_method": "kakaopay"}

        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(lambda _: self.client.post(endpoint, json=changed), range(3)))
        self.assertTrue(all(response.status_code == 200 for response in responses))
        self.assertEqual({response.json()["order_number"] for response in responses}, {"002"})
        self.assertEqual(self.client.post(endpoint, json=self.order).json(), first.json())
        self.assertEqual(self.count(), 2)

    def test_concurrent_kiosks_assign_one_number_per_request(self):
        endpoint = "/api/orders/complete"
        orders = [{**self.order, "request_id": str(uuid4())} for _ in range(8)]
        with ThreadPoolExecutor(max_workers=12) as pool:
            responses = list(pool.map(lambda order: self.client.post(endpoint, json=order), orders * 3))
        for response in responses:
            self.assertEqual(response.status_code, 200, response.text)

        expected_numbers = {f"{number:03d}" for number in range(1, len(orders) + 1)}
        self.assertEqual({response.json()["order_number"] for response in responses}, expected_numbers)
        for first, second, third in zip(responses, responses[8:], responses[16:]):
            self.assertEqual(first.json(), second.json())
            self.assertEqual(first.json(), third.json())
        self.assertEqual(self.count(), len(orders))

    def test_legacy_receipt_and_number_survive_migration(self):
        legacy = self.db.with_name("legacy.sqlite3")
        endpoint = "/api/orders/complete"
        payload = {**self.order, "items": [{**item, "options": []} for item in self.order["items"]]}
        fingerprint = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        receipt = {
            "order_id": str(uuid4()), "request_id": payload["request_id"], "total": 7500,
            "payment_status": "simulated", "status": "completed", "order_number": "007",
        }
        with closing(sqlite3.connect(legacy)) as db, db:
            db.execute("CREATE TABLE orders (request_id TEXT PRIMARY KEY, payload TEXT NOT NULL, result TEXT NOT NULL)")
            db.execute("CREATE TABLE order_numbers (number INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE)")
            db.execute("INSERT INTO orders VALUES (?, ?, ?)", (payload["request_id"], fingerprint, json.dumps(receipt)))
            db.execute("INSERT INTO order_numbers VALUES (?, ?)", (7, payload["request_id"]))

        with patch.dict(os.environ, CAIFE_ORDER_DB_FILE=str(legacy)):
            command.upgrade(self.migration, "head")
            command.upgrade(self.migration, "head")
            retry = self.client.post(endpoint, json=self.order)
            self.assertEqual(retry.status_code, 200, retry.text)
            self.assertEqual(retry.json(), receipt)
            fresh = self.client.post(endpoint, json={**self.order, "request_id": str(uuid4())})
            self.assertEqual(fresh.status_code, 200, fresh.text)
            # 기존 영수증은 그대로 돌려주고, 새 주문은 영업일 기준 번호(001부터)를 받는다.
            self.assertEqual(fresh.json()["order_number"], "001")

    def test_order_numbers_restart_after_closing_time(self):
        from datetime import datetime
        from app import order_storage
        endpoint = "/api/orders/complete"
        kst = order_storage.BUSINESS_TZ

        def submit(moment):
            with patch.object(order_storage, "now", return_value=moment):
                response = self.client.post(endpoint, json={**self.order, "request_id": str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        first = submit(datetime(2026, 12, 3, 20, 59, tzinfo=kst))
        second = submit(datetime(2026, 12, 3, 20, 59, 59, tzinfo=kst))
        after_close = submit(datetime(2026, 12, 3, 21, 0, tzinfo=kst))
        next_morning = submit(datetime(2026, 12, 4, 9, 30, tzinfo=kst))
        self.assertEqual([r["order_number"] for r in (first, second, after_close, next_morning)], ["001", "002", "001", "002"])
        self.assertEqual([r["business_date"] for r in (first, after_close, next_morning)], ["2026-12-03", "2026-12-04", "2026-12-04"])
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute("SELECT business_date, daily_number FROM order_numbers ORDER BY number").fetchall()
        self.assertEqual(rows, [("2026-12-03", 1), ("2026-12-03", 2), ("2026-12-04", 1), ("2026-12-04", 2)])

    def test_changed_retry_is_rejected(self):
        self.assertEqual(self.client.post("/api/orders", json=self.order).status_code, 200)
        changed = {**self.order, "dining": "매장 이용"}
        self.assertEqual(self.client.post("/api/orders", json=changed).status_code, 409)
        self.assertEqual(self.count(), 1)

    def test_simultaneous_retries_do_not_duplicate_an_order(self):
        def submit(_):
            with TestClient(app) as client:
                return client.post("/api/orders", json=self.order)

        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(submit, range(4)))
        self.assertEqual([response.status_code for response in responses], [200] * 4)
        self.assertEqual(len({response.json()["order_id"] for response in responses}), 1)
        self.assertEqual(self.count(), 1)

    def test_unknown_or_changed_prices_and_menu_are_not_saved(self):
        for change, status in [
            ({"expected_total": 1}, 409),
            ({"items": [{"menu_id": "unknown", "quantity": 1}]}, 400),
            ({"items": [{"menu_id": "missing", "quantity": 1}]}, 400),
            ({"items": [{"menu_id": "coffee", "quantity": 1, "price": 1}]}, 422),
        ]:
            with self.subTest(change=change):
                self.assertEqual(self.client.post("/api/orders", json={**self.order, **change}).status_code, status)
                self.assertEqual(self.count(), 0)

    def test_invalid_quantities_and_unverified_options_are_rejected(self):
        for item in [
            {"menu_id": "coffee", "quantity": 0},
            {"menu_id": "coffee", "quantity": -1},
            {"menu_id": "coffee", "quantity": True},
        ]:
            with self.subTest(item=item):
                self.assertEqual(self.client.post("/api/orders", json={**self.order, "items": [item]}).status_code, 422)
        self.assertEqual(self.count(), 0)

    def test_ice_americano_options_are_priced_and_saved(self):
        items = json.loads(self.menus.read_text(encoding="utf-8"))
        items += [{"id": "ice-americano", "name": "아메리카노", "group": "음료", "categories": ["커피"], "temperature": "ICE", "price": 2000},
                  {"id": "hot-americano", "name": "아메리카노", "group": "음료", "categories": ["커피"], "temperature": "HOT", "price": 2000}]
        self.menus.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        menus = self.client.get("/api/menus").json()["items"]
        iced = next(item for item in menus if item["id"] == "ice-americano")
        hot = next(item for item in menus if item["id"] == "hot-americano")
        self.assertEqual(len(iced["option_groups"]), 4)
        self.assertEqual([group["id"] for group in hot["option_groups"]], ["tumbler", "shot", "sweet", "topping"])
        request = {**self.order,
                   "items": [{"menu_id": "ice-americano", "quantity": 2,
                              "options": ["shot_1", "stevia"]},
                             {"menu_id": "ice-americano", "quantity": 1, "options": []}],
                   "expected_total": 8400}
        response = self.client.post("/api/orders", json=request)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["total"], 8400)
        self.assertEqual(result["items"][0]["base_price"], 2000)
        self.assertEqual(result["items"][0]["unit_price"], 3200)
        self.assertEqual(result["items"][0]["line_total"], 6400)
        self.assertEqual([x["id"] for x in result["items"][0]["selected_options"]], ["shot_1", "stevia"])
        self.assertEqual(self.count(), 1)

    def test_common_options_follow_menu_category(self):
        items = json.loads(self.menus.read_text(encoding="utf-8"))
        items.extend([
            {"id": "latte", "name": "카페라떼", "group": "음료", "categories": ["커피"], "price": 3500},
            {"id": "decaf", "name": "디카페인 라떼", "group": "음료", "categories": ["디카페인"], "price": 4000},
            {"id": "frozen", "name": "커피프라페", "group": "음료", "categories": ["스무디&프라페"], "price": 4200},
            {"id": "tea", "name": "차", "group": "음료", "categories": ["티"], "price": 3000},
            {"id": "juice", "name": "주스", "group": "음료", "categories": ["에이드&주스"], "price": 4500},
            {"id": "dessert", "name": "빵", "group": "푸드", "categories": ["디저트"], "price": 3500},
        ])
        self.menus.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        menus = {item["id"]: item for item in self.client.get("/api/menus").json()["items"]}
        for menu_id in ("latte", "decaf", "frozen", "tea", "juice"):
            self.assertEqual([group["id"] for group in menus[menu_id]["option_groups"]],
                             ["tumbler", "shot", "sweet", "topping"])
        self.assertEqual(menus["dessert"]["option_groups"], [])
        request = {**self.order, "items": [{"menu_id": "latte", "quantity": 2, "options": ["shot_1"]}],
                   "expected_total": 8200}
        response = self.client.post("/api/orders", json=request)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total"], 8200)
        self.assertEqual(response.json()["items"][0]["unit_price"], 4100)
        tea_order = {**self.order, "request_id": str(uuid4()),
                     "items": [{"menu_id": "tea", "quantity": 2, "options": ["shot_1"]}],
                     "expected_total": 7200}
        tea_response = self.client.post("/api/orders", json=tea_order)
        self.assertEqual(tea_response.status_code, 200, tea_response.text)
        self.assertEqual(tea_response.json()["items"][0]["unit_price"], 3600)
        self.assertEqual(tea_response.json()["total"], 7200)

    def test_known_canned_drinks_have_no_options_and_reject_addons(self):
        ids = ["8853a28ec06e1954e465", "2e6b54579f37b9c096f5",
               "db7a60ef5ca79661e13e", "0acead61b4f25392fe42",
               "e03f9ecdc7158033b271", "7ff23889065e4b89636d",
               "6e2fe719f1f23be77d0e"]
        items = json.loads(self.menus.read_text(encoding="utf-8"))
        items.extend({"id": menu_id, "name": "캔 음료", "group": "음료", "price": 2000}
                     for menu_id in ids)
        self.menus.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        menus = {item["id"]: item for item in self.client.get("/api/menus").json()["items"]}
        for menu_id in ids:
            with self.subTest(menu_id=menu_id):
                self.assertEqual(menus[menu_id]["option_groups"], [])
                request = {**self.order, "request_id": str(uuid4()),
                           "items": [{"menu_id": menu_id, "quantity": 1, "options": ["shot_1"]}],
                           "expected_total": 2600}
                self.assertEqual(self.client.post("/api/orders", json=request).status_code, 400)
        self.assertEqual(self.count(), 0)
        basic = {**self.order, "request_id": str(uuid4()),
                 "items": [{"menu_id": ids[0], "quantity": 2, "options": []}],
                 "expected_total": 4000}
        response = self.client.post("/api/orders", json=basic)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total"], 4000)

    def test_invalid_options_conflicting_group_and_false_total_are_rejected(self):
        items = json.loads(self.menus.read_text(encoding="utf-8"))
        items.append({"id": "ice-americano", "name": "아메리카노", "group": "음료", "categories": ["커피"], "temperature": "ICE", "price": 2000})
        self.menus.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        for menu_id, options, total, status in [
            ("coffee", ["shot_1"], 2600, 400),
            ("ice-americano", ["shot_1", "shot_2"], 3800, 400),
            ("ice-americano", ["stevia", "condensed_milk"], 3300, 400),
            ("ice-americano", ["stevia", "stevia"], 3200, 400),
            ("ice-americano", ["shot_1"], 2000, 409),
        ]:
            with self.subTest(menu=menu_id, options=options):
                request = {**self.order, "items": [{"menu_id": menu_id, "quantity": 1, "options": options}],
                           "expected_total": total}
                self.assertEqual(self.client.post("/api/orders", json=request).status_code, status)
                self.assertEqual(self.count(), 0)

    def test_unverified_option_definitions_from_menu_file_are_not_used(self):
        items = json.loads(self.menus.read_text(encoding="utf-8"))
        items[0]["option_groups"] = [{"id": "fake", "choices": [{"id": "fake", "price": -1000}]}]
        self.menus.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        menu = self.client.get("/api/menus").json()["items"][0]
        self.assertNotIn("option_groups", menu)
        request = {**self.order, "items": [{"menu_id": "coffee", "quantity": 1, "options": ["fake"]}],
                   "expected_total": 1000}
        self.assertEqual(self.client.post("/api/orders", json=request).status_code, 400)
        self.assertEqual(self.count(), 0)

    def test_invalid_id_supplies_or_duplicate_menu_is_rejected(self):
        for change in [
            {"request_id": "invalid"},
            {"supplies": ["self", "straw"]},
            {"items": [{"menu_id": "coffee", "quantity": 1}, {"menu_id": "coffee", "quantity": 1}]},
        ]:
            with self.subTest(change=change):
                self.assertEqual(self.client.post("/api/orders", json={**self.order, **change}).status_code, 422)
        self.assertEqual(self.count(), 0)

    def test_storage_failure_is_reported(self):
        error = OperationalError(None, None, RuntimeError("private path"))
        with patch("app.order_storage.order_engine", side_effect=error):
            response = self.client.post("/api/orders", json=self.order)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.text)


if __name__ == "__main__":
    unittest.main()
