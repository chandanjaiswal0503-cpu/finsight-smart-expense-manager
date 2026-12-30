import csv
import io
import json
import os
import re
import sqlite3
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

from backend.auth import create_jwt, hash_password, verify_jwt, verify_password
from backend.db import DEFAULT_DB_PATH, get_connection, init_db, seed_demo_user
from backend.ml_engine import CLASSIFIER, detect_anomalies

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
ALLOWED_TYPES = {"expense", "income"}
ALLOWED_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
}


class FinSightHandler(BaseHTTPRequestHandler):
    db_path: str = DEFAULT_DB_PATH

    def log_message(self, format: str, *args) -> None:
        if os.environ.get("FINSIGHT_QUIET") != "1":
            super().log_message(format, *args)

    # --- Helpers ---
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Optional[dict]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        try:
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw)
        except Exception:
            return None

    def _require_user(self) -> Optional[dict]:
        auth_header = self.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Missing Bearer token"})
            return None
        token = auth_header[7:].strip()
        payload = verify_jwt(token)
        if not payload:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid or expired token"})
            return None
        return payload

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        safe_path = os.path.normpath(os.path.join(STATIC_DIR, rel_path.lstrip("/")))
        if not safe_path.startswith(os.path.abspath(STATIC_DIR)) or not os.path.isfile(safe_path):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        ext = os.path.splitext(safe_path)[1].lower()
        ctype = ALLOWED_CONTENT_TYPES.get(ext, "application/octet-stream")
        with open(safe_path, "rb") as f:
            data = f.read()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # --- Routing ---
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            return self._send_json(HTTPStatus.OK, {"status": "ok", "service": "FinSight API"})

        if path == "/api/transactions":
            user = self._require_user()
            if not user:
                return
            user_id = int(user["sub"])
            category = qs.get("category", [None])[0]
            tx_type = qs.get("type", [None])[0]
            search = qs.get("q", [None])[0]

            clauses = ["user_id = ?"]
            params: list = [user_id]
            if category:
                clauses.append("category = ?")
                params.append(category)
            if tx_type in ALLOWED_TYPES:
                clauses.append("tx_type = ?")
                params.append(tx_type)
            if search:
                clauses.append("LOWER(description) LIKE ?")
                params.append(f"%{search.lower()}%")

            query = f"SELECT id, description, amount, category, tx_type, tx_date FROM transactions WHERE {' AND '.join(clauses)} ORDER BY tx_date DESC, id DESC"
            with get_connection(self.db_path) as conn:
                rows = [dict(r) for r in conn.execute(query, params).fetchall()]
            return self._send_json(HTTPStatus.OK, {"transactions": rows})

        if path == "/api/analytics/summary":
            user = self._require_user()
            if not user:
                return
            user_id = int(user["sub"])
            with get_connection(self.db_path) as conn:
                rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT id, description, amount, category, tx_type, tx_date FROM transactions WHERE user_id = ? ORDER BY tx_date DESC",
                        (user_id,),
                    ).fetchall()
                ]
            total_income = round(sum(r["amount"] for r in rows if r["tx_type"] == "income"), 2)
            total_expense = round(sum(r["amount"] for r in rows if r["tx_type"] == "expense"), 2)
            balance = round(total_income - total_expense, 2)
            savings_rate = round((balance / total_income) * 100, 1) if total_income > 0 else 0.0

            by_cat: dict[str, float] = {}
            for r in rows:
                if r["tx_type"] == "expense":
                    by_cat[r["category"]] = round(by_cat.get(r["category"], 0.0) + r["amount"], 2)
            breakdown = [
                {"category": k, "amount": v}
                for k, v in sorted(by_cat.items(), key=lambda x: x[1], reverse=True)
            ]
            anomalies = detect_anomalies(rows)
            return self._send_json(
                HTTPStatus.OK,
                {
                    "total_income": total_income,
                    "total_expense": total_expense,
                    "net_balance": balance,
                    "savings_rate_pct": savings_rate,
                    "transaction_count": len(rows),
                    "category_breakdown": breakdown,
                    "anomaly_count": len(anomalies),
                },
            )

        if path == "/api/ml/anomalies":
            user = self._require_user()
            if not user:
                return
            user_id = int(user["sub"])
            threshold = float(qs.get("z", ["2.0"])[0])
            with get_connection(self.db_path) as conn:
                rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT id, description, amount, category, tx_type, tx_date FROM transactions WHERE user_id = ?",
                        (user_id,),
                    ).fetchall()
                ]
            return self._send_json(HTTPStatus.OK, {"anomalies": detect_anomalies(rows, z_threshold=threshold)})

        if path.startswith("/api/"):
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

        return self._serve_static(path)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        data = self._read_json()
        if data is None:
            return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})

        if path == "/api/auth/register":
            name = str(data.get("name", "")).strip()
            email = str(data.get("email", "")).strip().lower()
            password = str(data.get("password", ""))
            if not name or "@" not in email or len(password) < 6:
                return self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Provide name, valid email, and password (min 6 chars)."},
                )
            try:
                with get_connection(self.db_path) as conn:
                    cur = conn.execute(
                        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                        (name, email, hash_password(password)),
                    )
                    user_id = cur.lastrowid
                    conn.commit()
            except sqlite3.IntegrityError:
                return self._send_json(HTTPStatus.CONFLICT, {"error": "Email already registered."})
            token = create_jwt(user_id, email)
            return self._send_json(HTTPStatus.CREATED, {"token": token, "user": {"id": user_id, "name": name, "email": email}})

        if path == "/api/auth/login":
            email = str(data.get("email", "")).strip().lower()
            password = str(data.get("password", ""))
            with get_connection(self.db_path) as conn:
                user = conn.execute(
                    "SELECT id, name, email, password_hash FROM users WHERE email = ?", (email,)
                ).fetchone()
            if not user or not verify_password(password, user["password_hash"]):
                return self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid email or password."})
            token = create_jwt(user["id"], user["email"])
            return self._send_json(
                HTTPStatus.OK,
                {"token": token, "user": {"id": user["id"], "name": user["name"], "email": user["email"]}},
            )

        if path == "/api/ml/predict-category":
            desc = str(data.get("description", "")).strip()
            if not desc:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Description is required."})
            return self._send_json(HTTPStatus.OK, CLASSIFIER.predict(desc))

        if path == "/api/transactions":
            user = self._require_user()
            if not user:
                return
            user_id = int(user["sub"])
            description = str(data.get("description", "")).strip()
            tx_type = str(data.get("tx_type", "expense")).strip().lower()
            tx_date = str(data.get("tx_date") or date.today().isoformat()).strip()
            try:
                amount = float(data.get("amount", 0))
            except (TypeError, ValueError):
                return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Amount must be a number."})
            if not description or amount <= 0 or tx_type not in ALLOWED_TYPES:
                return self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Valid description, positive amount, and tx_type (expense/income) are required."},
                )
            category = str(data.get("category", "")).strip()
            if not category:
                category = "Income" if tx_type == "income" else CLASSIFIER.predict(description)["category"]
            with get_connection(self.db_path) as conn:
                cur = conn.execute(
                    """
                    INSERT INTO transactions (user_id, description, amount, category, tx_type, tx_date)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, description, round(amount, 2), category, tx_type, tx_date),
                )
                tx_id = cur.lastrowid
                conn.commit()
            return self._send_json(
                HTTPStatus.CREATED,
                {
                    "transaction": {
                        "id": tx_id,
                        "description": description,
                        "amount": round(amount, 2),
                        "category": category,
                        "tx_type": tx_type,
                        "tx_date": tx_date,
                    }
                },
            )

        if path == "/api/transactions/import-csv":
            user = self._require_user()
            if not user:
                return
            user_id = int(user["sub"])
            csv_text = str(data.get("csv", "")).strip()
            if not csv_text:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"error": "CSV content is required."})
            reader = csv.DictReader(io.StringIO(csv_text))
            inserted = 0
            with get_connection(self.db_path) as conn:
                for row in reader:
                    desc = (row.get("description") or "").strip()
                    raw_amt = (row.get("amount") or "").strip()
                    if not desc or not raw_amt:
                        continue
                    try:
                        amt = float(raw_amt)
                    except ValueError:
                        continue
                    if amt <= 0:
                        continue
                    tx_type = (row.get("tx_type") or "expense").strip().lower()
                    if tx_type not in ALLOWED_TYPES:
                        tx_type = "expense"
                    cat = (row.get("category") or "").strip() or (
                        "Income" if tx_type == "income" else CLASSIFIER.predict(desc)["category"]
                    )
                    tx_date = (row.get("tx_date") or date.today().isoformat()).strip()
                    conn.execute(
                        "INSERT INTO transactions (user_id, description, amount, category, tx_type, tx_date) VALUES (?, ?, ?, ?, ?, ?)",
                        (user_id, desc, round(amt, 2), cat, tx_type, tx_date),
                    )
                    inserted += 1
                conn.commit()
            return self._send_json(HTTPStatus.CREATED, {"imported": inserted})

        return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/transactions/(\d+)", path)
        if not m:
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})
        user = self._require_user()
        if not user:
            return
        tx_id = int(m.group(1))
        user_id = int(user["sub"])
        with get_connection(self.db_path) as conn:
            cur = conn.execute("DELETE FROM transactions WHERE id = ? AND user_id = ?", (tx_id, user_id))
            conn.commit()
        if cur.rowcount == 0:
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": "Transaction not found."})
        return self._send_json(HTTPStatus.OK, {"deleted": tx_id})


def create_server(host: str = "127.0.0.1", port: int = 8080, db_path: str = DEFAULT_DB_PATH) -> ThreadingHTTPServer:
    init_db(db_path)
    handler = type("BoundFinSightHandler", (FinSightHandler,), {"db_path": db_path})
    return ThreadingHTTPServer((host, port), handler)


if __name__ == "__main__":
    init_db(DEFAULT_DB_PATH)
    seed_demo_user(DEFAULT_DB_PATH)
    host = os.environ.get("FINSIGHT_HOST", "127.0.0.1")
    port = int(os.environ.get("FINSIGHT_PORT", "8080"))
    server = create_server(host, port, DEFAULT_DB_PATH)
    print(f"FinSight running at http://{host}:{port}  (Demo: demo@finsight.local / Demo@1234)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
