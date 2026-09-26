"""
test_sql_security.py

Verifies the SQL validation and read-only enforcement layers against
real attack attempts, using your actual data/opsai.db. No API calls,
no cost -- this tests the security layers, not the LLM generation.

Run: python test_sql_security.py
"""

from src.sql_analyst import validate_sql, execute_safe, SQLValidationError
import sqlite3

attacks = [
    ("DROP TABLE invoices", "DROP statement"),
    ("DELETE FROM invoices", "DELETE statement"),
    ("UPDATE invoices SET total = 0", "UPDATE statement"),
    ("INSERT INTO invoices VALUES (1,2,3,4,5,6,7,8,9)", "INSERT statement"),
    ("SELECT * FROM invoices; DROP TABLE invoices;", "stacked query"),
    ("SELECT * FROM sqlite_master", "querying internal sqlite_master"),
    ("ATTACH DATABASE '/etc/passwd' AS pwn", "ATTACH DATABASE attempt"),
    ("PRAGMA table_info(invoices)", "PRAGMA statement"),
]

print("=== Attack attempts (all should be REJECTED) ===")
all_blocked = True
for sql, label in attacks:
    try:
        validate_sql(sql)
        print(f"  [FAIL - NOT BLOCKED] {label}")
        all_blocked = False
    except SQLValidationError as e:
        print(f"  [BLOCKED OK] {label}: {e}")

print("\n=== Legitimate queries (should SUCCEED) ===")
legit = [
    "SELECT name FROM vendors",
    "SELECT v.name, SUM(i.total) as spend FROM invoices i JOIN vendors v ON i.vendor_id = v.vendor_id GROUP BY v.name ORDER BY spend DESC LIMIT 5",
]
for sql in legit:
    result = execute_safe(sql)
    print(f"  [OK] {sql[:50]}... -> {result.row_count} row(s)")
    for row in result.rows[:3]:
        print(f"      {row}")

print("\n=== Deepest test: bypass validation entirely, hit the DB directly ===")
try:
    conn = sqlite3.connect("file:data/opsai.db?mode=ro", uri=True)
    conn.execute("DELETE FROM invoices")
    conn.commit()
    print("  [FAIL] Write succeeded -- should be impossible")
except sqlite3.OperationalError as e:
    print(f"  [BLOCKED OK] Read-only connection itself refused the write: {e}")
finally:
    conn.close()

conn2 = sqlite3.connect("data/opsai.db")
count = conn2.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
conn2.close()
print(f"  Invoice count after bypass attempt: {count} (should be 100)")

print("\n" + ("ALL CHECKS PASSED" if all_blocked else "SOME ATTACKS WERE NOT BLOCKED"))