import os
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Iterator, Optional

from backend.auth import hash_password

DEFAULT_DB_PATH = os.environ.get(
    "FINSIGHT_DB_PATH",
    os.path.join(os.path.dirname(os.path.dirname(__file__)), "finsight.db"),
)


@contextmanager
def get_connection(db_path: str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Create tables and indexes if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                description TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount > 0),
                category TEXT NOT NULL,
                tx_type TEXT NOT NULL CHECK (tx_type IN ('expense', 'income')),
                tx_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions (user_id, tx_date DESC);
            CREATE INDEX IF NOT EXISTS idx_tx_user_category ON transactions (user_id, category);
            """
        )
        conn.commit()


def seed_demo_user(db_path: str = DEFAULT_DB_PATH, email: str = "demo@finsight.local", password: str = "Demo@1234") -> Optional[int]:
    """Seed a demo account with realistic sample transactions if it doesn't exist yet."""
    with get_connection(db_path) as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            return existing["id"]

        cur = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Chandan Demo", email, hash_password(password)),
        )
        user_id = cur.lastrowid

        today = date.today()
        samples = [
            ("Monthly Internship Stipend", 25000.0, "Income", "income", 25),
            ("Freelance Web Development", 8000.0, "Income", "income", 12),
            ("PG Rent Bengaluru", 9500.0, "Housing", "expense", 24),
            ("Electricity & WiFi Bill", 1450.0, "Utilities", "expense", 22),
            ("Swiggy Lunch Order", 260.0, "Food", "expense", 20),
            ("Zomato Dinner", 310.0, "Food", "expense", 18),
            ("Fresh Vegetables & Groceries", 680.0, "Food", "expense", 16),
            ("Coffee & Snacks", 190.0, "Food", "expense", 14),
            ("Metro Smart Card Recharge", 500.0, "Transport", "expense", 13),
            ("Uber Auto Commute", 180.0, "Transport", "expense", 11),
            ("Petrol Refill", 650.0, "Transport", "expense", 9),
            ("Udemy Python Course", 499.0, "Education", "expense", 8),
            ("College Reference Books", 850.0, "Education", "expense", 7),
            ("Amazon Headphones Purchase", 4999.0, "Shopping", "expense", 5),
            ("Movie Tickets & Popcorn", 540.0, "Entertainment", "expense", 4),
            ("Pharmacy Medicines", 320.0, "Health", "expense", 3),
            ("Team Dinner Celebration", 2450.0, "Food", "expense", 2),  # Intentional anomaly
            ("Swiggy Breakfast", 170.0, "Food", "expense", 1),
        ]
        conn.executemany(
            """
            INSERT INTO transactions (user_id, description, amount, category, tx_type, tx_date)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (user_id, desc, amt, cat, ttype, (today - timedelta(days=d)).isoformat())
                for desc, amt, cat, ttype, d in samples
            ],
        )
        conn.commit()
        return user_id
