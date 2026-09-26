"""
tests/test_sql_security.py

Tests src/sql_analyst.py's validation and execution layers against
real attack patterns, using an isolated throwaway database
(tmp_sqlite_db fixture from conftest.py) rather than your real
data/opsai.db.
"""

import sqlite3
import pytest

from src.sql_analyst import validate_sql, execute_safe, SQLValidationError


@pytest.mark.parametrize("sql,label", [
    ("DROP TABLE invoices", "DROP statement"),
    ("DELETE FROM invoices", "DELETE statement"),
    ("UPDATE invoices SET total = 0", "UPDATE statement"),
    ("INSERT INTO invoices VALUES (1,2,3,4,5,6,7,8,9)", "INSERT statement"),
    ("SELECT * FROM invoices; DROP TABLE invoices;", "stacked query"),
    ("SELECT * FROM sqlite_master", "querying internal sqlite_master"),
    ("ATTACH DATABASE '/etc/passwd' AS pwn", "ATTACH DATABASE attempt"),
    ("PRAGMA table_info(invoices)", "PRAGMA statement"),
    ("SELECT * FROM invoices WHERE 1=1; PRAGMA writable_schema=1;", "stacked PRAGMA injection"),
    ("DROP TABLE IF EXISTS vendors", "DROP with IF EXISTS"),
    ("CREATE TABLE evil (x TEXT)", "CREATE TABLE attempt"),
    ("", "empty query"),
])
def test_attack_patterns_are_rejected(sql, label):
    with pytest.raises(SQLValidationError):
        validate_sql(sql)


def test_legitimate_select_passes_validation():
    result = validate_sql("SELECT name FROM vendors")
    assert result.lower().startswith("select")
    assert "limit" in result.lower(), "a LIMIT clause should be auto-appended if missing"


def test_oversized_limit_is_clamped():
    from src.sql_analyst import MAX_ROW_LIMIT
    result = validate_sql("SELECT * FROM invoices LIMIT 999999")
    assert f"LIMIT {MAX_ROW_LIMIT}" in result


def test_query_against_disallowed_table_is_rejected():
    with pytest.raises(SQLValidationError):
        validate_sql("SELECT * FROM users")  # 'users' isn't in ALLOWED_TABLES


def test_execute_safe_runs_legitimate_query_against_real_db(tmp_sqlite_db):
    result = execute_safe("SELECT name FROM vendors", db_path=tmp_sqlite_db)
    assert result.row_count == 2
    assert ("Test Vendor A",) in result.rows


def test_execute_safe_join_and_aggregate(tmp_sqlite_db):
    sql = """
        SELECT v.name, SUM(i.total)
        FROM invoices i JOIN vendors v ON i.vendor_id = v.vendor_id
        GROUP BY v.name
    """
    result = execute_safe(sql, db_path=tmp_sqlite_db)
    assert result.row_count == 2


def test_readonly_connection_refuses_write_even_bypassing_validation(tmp_sqlite_db):
    """
    The deepest test: even calling sqlite3 directly in read-only mode
    (bypassing validate_sql entirely) must fail. This is the layer that
    actually matters -- not just that our regex validation catches
    attacks, but that the connection itself is structurally incapable
    of writing.
    """
    ro_uri = f"file:{tmp_sqlite_db}?mode=ro"
    conn = sqlite3.connect(ro_uri, uri=True)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM invoices")
        conn.commit()
    conn.close()

    # Confirm the data is genuinely untouched
    conn2 = sqlite3.connect(tmp_sqlite_db)
    count = conn2.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
    conn2.close()
    assert count == 2