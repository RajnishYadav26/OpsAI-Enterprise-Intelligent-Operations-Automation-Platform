"""
scripts/build_database.py

Builds a real SQLite database from the synthetic invoice data already
generated for Phase 2 (data/vendor_invoice_history.json), so the
text-to-SQL analyst has something genuine to query -- not toy rows
invented just for this feature.

Creates two tables:
  vendors(vendor_id, name)
  invoices(invoice_id, vendor_id, invoice_date, subtotal, tax, discount,
           total, is_anomaly)

Run from opsai/ root: python scripts/build_database.py
Output: data/opsai.db
"""

import json
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE_DATA = BASE_DIR / "data" / "vendor_invoice_history.json"
DB_PATH = BASE_DIR / "data" / "opsai.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS vendors (
    vendor_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    invoice_id TEXT PRIMARY KEY,
    vendor_id INTEGER NOT NULL,
    invoice_date TEXT NOT NULL,
    subtotal REAL NOT NULL,
    tax REAL NOT NULL,
    discount REAL NOT NULL DEFAULT 0,
    total REAL NOT NULL,
    is_anomaly INTEGER NOT NULL DEFAULT 0,
    anomaly_type TEXT,
    FOREIGN KEY (vendor_id) REFERENCES vendors(vendor_id)
);
"""


def build():
    records = json.loads(SOURCE_DATA.read_text())

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()  # rebuild clean each time this script runs

    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)

    vendor_ids: dict[str, int] = {}
    for record in records:
        vendor_name = record["vendor"]
        if vendor_name not in vendor_ids:
            cur = conn.execute("INSERT INTO vendors (name) VALUES (?)", (vendor_name,))
            vendor_ids[vendor_name] = cur.lastrowid

    for record in records:
        conn.execute(
            """INSERT INTO invoices
               (invoice_id, vendor_id, invoice_date, subtotal, tax, discount, total, is_anomaly, anomaly_type)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                record["invoice_number"],
                vendor_ids[record["vendor"]],
                record["invoice_date"],
                record["subtotal"],
                record["tax"],
                record.get("discount", 0),
                record["total"],
                1 if record.get("is_anomaly") else 0,
                record.get("anomaly_type"),
            ),
        )

    conn.commit()

    vendor_count = conn.execute("SELECT COUNT(*) FROM vendors").fetchone()[0]
    invoice_count = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
    conn.close()

    print(f"Database built at {DB_PATH}")
    print(f"  {vendor_count} vendors")
    print(f"  {invoice_count} invoices")


if __name__ == "__main__":
    build()