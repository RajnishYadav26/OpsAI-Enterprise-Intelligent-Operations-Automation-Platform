"""
tests/conftest.py

Shared pytest fixtures. Fixtures here are automatically available to
every test file in tests/ without importing them explicitly.
"""

import json
import sqlite3
from pathlib import Path

import pytest


@pytest.fixture
def tmp_sqlite_db(tmp_path: Path) -> Path:
    """
    A throwaway SQLite database, isolated per test via pytest's tmp_path,
    so tests never touch your real data/opsai.db. Same schema as
    scripts/build_database.py.
    """
    db_path = tmp_path / "test_opsai.db"
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE vendors (
            vendor_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL
        );
        CREATE TABLE invoices (
            invoice_id TEXT PRIMARY KEY,
            vendor_id INTEGER NOT NULL,
            invoice_date TEXT NOT NULL,
            subtotal REAL NOT NULL,
            tax REAL NOT NULL,
            discount REAL NOT NULL DEFAULT 0,
            total REAL NOT NULL,
            is_anomaly INTEGER NOT NULL DEFAULT 0,
            anomaly_type TEXT
        );
    """)
    conn.execute("INSERT INTO vendors (name) VALUES ('Test Vendor A')")
    conn.execute("INSERT INTO vendors (name) VALUES ('Test Vendor B')")
    conn.execute(
        "INSERT INTO invoices (invoice_id, vendor_id, invoice_date, subtotal, tax, discount, total, is_anomaly) "
        "VALUES ('INV-T001', 1, '2026-01-01', 1000, 130, 0, 1130, 0)"
    )
    conn.execute(
        "INSERT INTO invoices (invoice_id, vendor_id, invoice_date, subtotal, tax, discount, total, is_anomaly) "
        "VALUES ('INV-T002', 2, '2026-01-02', 5000, 650, 0, 5650, 1)"
    )
    conn.commit()
    conn.close()
    return db_path


@pytest.fixture
def isolated_review_env(tmp_path, monkeypatch):
    """
    Points review.py's LOG_PATH and DECISIONS_PATH at throwaway files for
    the duration of a test, so review tests never touch your real
    logs/pipeline_log.jsonl or data/review_decisions.jsonl.
    """
    import src.review as review_module

    fake_log = tmp_path / "pipeline_log.jsonl"
    fake_decisions = tmp_path / "review_decisions.jsonl"
    monkeypatch.setattr(review_module, "LOG_PATH", fake_log)
    monkeypatch.setattr(review_module, "DECISIONS_PATH", fake_decisions)
    return fake_log, fake_decisions