import json
import os
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

os.environ["FINSIGHT_QUIET"] = "1"

from app import create_server
from backend.auth import create_jwt, hash_password, verify_jwt, verify_password
from backend.ml_engine import CLASSIFIER, detect_anomalies


class FinSightUnitAndAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.server = create_server("127.0.0.1", 0, self.tmp.name)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        if os.path.exists(self.tmp.name):
            os.remove(self.tmp.name)

    def _req(self, method: str, path: str, body: dict | None = None, token: str | None = None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(f"{self.base}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_password_and_jwt(self) -> None:
        h = hash_password("Secret@123")
        self.assertTrue(verify_password("Secret@123", h))
        self.assertFalse(verify_password("wrong", h))
        tok = create_jwt(42, "a@b.com")
        self.assertEqual(verify_jwt(tok)["sub"], "42")
        self.assertIsNone(verify_jwt(tok + "tampered"))

    def test_ml_classifier_and_anomalies(self) -> None:
        self.assertEqual(CLASSIFIER.predict("Swiggy biryani dinner")["category"], "Food")
        self.assertEqual(CLASSIFIER.predict("Uber metro commute")["category"], "Transport")
        txs = [
            {"id": 1, "description": "Lunch", "category": "Food", "amount": 200, "tx_type": "expense", "tx_date": "2026-12-01"},
            {"id": 2, "description": "Dinner", "category": "Food", "amount": 220, "tx_type": "expense", "tx_date": "2026-12-02"},
            {"id": 3, "description": "Snacks", "category": "Food", "amount": 180, "tx_type": "expense", "tx_date": "2026-12-03"},
            {"id": 4, "description": "Coffee", "category": "Food", "amount": 210, "tx_type": "expense", "tx_date": "2026-12-04"},
            {"id": 5, "description": "Party", "category": "Food", "amount": 2500, "tx_type": "expense", "tx_date": "2026-12-05"},
        ]
        anomalies = detect_anomalies(txs, z_threshold=1.9)
        self.assertEqual(len(anomalies), 1)
        self.assertEqual(anomalies[0]["id"], 5)

    def test_full_api_workflow_and_isolation(self) -> None:
        code, health = self._req("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertEqual(health["status"], "ok")

        # Unauthorized access blocked
        code, _ = self._req("GET", "/api/transactions")
        self.assertEqual(code, 401)

        # Register user A & B
        code, reg_a = self._req("POST", "/api/auth/register", {"name": "Alice", "email": "alice@test.com", "password": "Password1"})
        self.assertEqual(code, 201)
        tok_a = reg_a["token"]

        code, reg_b = self._req("POST", "/api/auth/register", {"name": "Bob", "email": "bob@test.com", "password": "Password1"})
        self.assertEqual(code, 201)
        tok_b = reg_b["token"]

        # Create transaction with auto ML categorization
        code, tx_res = self._req("POST", "/api/transactions", {"description": "Swiggy lunch", "amount": 250, "tx_type": "expense"}, token=tok_a)
        self.assertEqual(code, 201)
        self.assertEqual(tx_res["transaction"]["category"], "Food")
        tx_id = tx_res["transaction"]["id"]

        # CSV import
        csv_data = "description,amount,tx_type,tx_date\nMonthly salary,20000,income,2026-12-01\nUber cab,300,expense,2026-12-02"
        code, imp = self._req("POST", "/api/transactions/import-csv", {"csv": csv_data}, token=tok_a)
        self.assertEqual(code, 201)
        self.assertEqual(imp["imported"], 2)

        # Summary check
        code, summary = self._req("GET", "/api/analytics/summary", token=tok_a)
        self.assertEqual(code, 200)
        self.assertEqual(summary["total_income"], 20000.0)
        self.assertEqual(summary["total_expense"], 550.0)
        self.assertEqual(summary["net_balance"], 19450.0)

        # User B cannot see or delete User A's data
        code, b_list = self._req("GET", "/api/transactions", token=tok_b)
        self.assertEqual(code, 200)
        self.assertEqual(len(b_list["transactions"]), 0)
        code, _ = self._req("DELETE", f"/api/transactions/{tx_id}", token=tok_b)
        self.assertEqual(code, 404)

        # User A deletes own transaction
        code, _ = self._req("DELETE", f"/api/transactions/{tx_id}", token=tok_a)
        self.assertEqual(code, 200)


if __name__ == "__main__":
    unittest.main()
