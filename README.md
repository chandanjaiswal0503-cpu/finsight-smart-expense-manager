# FinSight — AI Expense Tracker & Anomaly Detection

A full-stack personal finance web app and REST API built with **Python**, **SQL (SQLite)**, **NumPy**, and **vanilla HTML/CSS/JavaScript**, designed around real-world backend engineering and ML fundamentals.

## Features
- **Secure Authentication** — Salted PBKDF2-HMAC-SHA256 password hashing and HS256 JWT tokens with per-user data isolation.
- **Full Transaction CRUD & CSV Import** — Add, search, filter, delete, and bulk-import transactions via REST APIs.
- **Auto-Categorization (NumPy Naive Bayes)** — Classifies expense descriptions into 9 categories using a Laplace-smoothed Multinomial Naive Bayes model.
- **Anomaly Detection** — Flags unusual spending spikes using per-category and global z-score analysis (`NumPy`).
- **Live Analytics Dashboard** — KPI cards (Income, Expenses, Net Balance, Savings Rate), category breakdown chart, and unusual spending alerts.
- **ML Engine & Tests** — Automated `unittest` coverage.

## Run Locally
```bash
python app.py
```
Open `http://127.0.0.1:8080` and sign in with the seeded demo account:
- Email: `demo@finsight.local`
- Password: `Demo@1234`

## Run Tests
```bash
python -m unittest discover -s tests -v
```
