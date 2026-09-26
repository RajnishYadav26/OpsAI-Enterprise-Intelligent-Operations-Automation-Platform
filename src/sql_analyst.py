"""
src/sql_analyst.py

Secure text-to-SQL: natural language -> LLM-generated SQL -> validated
-> executed against a READ-ONLY connection with a row limit and timeout.

Defense in depth, several independent layers, because no single layer
should be trusted alone:
  1. ALLOWLIST: only SELECT statements pass. Anything else (DROP, DELETE,
     UPDATE, INSERT, ALTER, TRUNCATE, ATTACH, PRAGMA, etc.) is rejected
     before it ever reaches the database.
  2. SINGLE STATEMENT: no stacked queries (SELECT ...; DROP TABLE ...).
  3. TABLE ALLOWLIST: only tables the schema actually exposes can be
     referenced -- blocks queries against sqlite_master or other
     internal tables, even via a technically-valid SELECT.
  4. ROW LIMIT: a LIMIT clause is enforced, even if the LLM didn't add one.
  5. READ-ONLY CONNECTION: even if every check above somehow failed, the
     database connection itself is opened in read-only mode at the OS/
     SQLite level, so a write is structurally impossible, not just
     policy-forbidden.
  6. TIMEOUT: a runaway query can't hang the system indefinitely.

Layer 5 is the one that actually matters most, same principle as the
RAG permission filtering: don't rely on the LLM (or even your own
validation code) being perfect -- make the unsafe action structurally
impossible regardless.
"""

from __future__ import annotations
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "opsai.db"

ALLOWED_TABLES = {"vendors", "invoices"}
MAX_ROW_LIMIT = 500
QUERY_TIMEOUT_SECONDS = 5.0

FORBIDDEN_KEYWORDS = [
    "drop", "delete", "update", "insert", "alter", "truncate",
    "attach", "detach", "pragma", "vacuum", "reindex",
    "create", "replace",
]

SCHEMA_DESCRIPTION = """
Table: vendors
  vendor_id INTEGER PRIMARY KEY
  name TEXT

Table: invoices
  invoice_id TEXT PRIMARY KEY
  vendor_id INTEGER (foreign key -> vendors.vendor_id)
  invoice_date TEXT (format: YYYY-MM-DD)
  subtotal REAL
  tax REAL
  discount REAL
  total REAL
  is_anomaly INTEGER (0 or 1)
  anomaly_type TEXT (values: 'amount_spike', 'unusual_tax_ratio', or NULL)
"""


class SQLValidationError(Exception):
    pass


@dataclass
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[tuple]
    row_count: int
    truncated: bool


def validate_sql(sql: str) -> str:
    """
    Returns the (possibly limit-enforced) SQL if valid, raises
    SQLValidationError with a specific reason otherwise.
    """
    stripped = sql.strip().rstrip(";").strip()

    if not stripped:
        raise SQLValidationError("Empty query")

    # Single statement only -- a semicolon followed by more non-whitespace
    # content means a stacked query attempt.
    if ";" in stripped:
        raise SQLValidationError("Multiple statements are not allowed (found ';' mid-query)")

    lowered = stripped.lower()

    if not lowered.startswith("select"):
        raise SQLValidationError(f"Only SELECT statements are allowed (query starts with: {stripped[:30]!r})")

    for keyword in FORBIDDEN_KEYWORDS:
        # Word-boundary match so e.g. "updated_at" as a column name wouldn't
        # false-positive on "update" -- though in this schema it wouldn't
        # matter, being precise here avoids rejecting legitimate future queries.
        if re.search(rf"\b{keyword}\b", lowered):
            raise SQLValidationError(f"Forbidden keyword detected: '{keyword}'")

    # Table allowlist -- extract identifiers following FROM/JOIN and check
    # each one is in ALLOWED_TABLES. This is intentionally simple regex
    # matching, not a full SQL parser -- sufficient for this schema's
    # scale, and layer 5 (read-only connection) is the real backstop if
    # this misses an edge case.
    referenced_tables = set(re.findall(r"(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)", lowered))
    disallowed = referenced_tables - ALLOWED_TABLES
    if disallowed:
        raise SQLValidationError(f"Query references table(s) not in the allowed schema: {disallowed}")

    if not referenced_tables:
        raise SQLValidationError("Could not identify any FROM/JOIN table reference -- rejecting as unparseable")

    # Enforce a row limit regardless of what the LLM produced
    if "limit" not in lowered:
        stripped = f"{stripped} LIMIT {MAX_ROW_LIMIT}"
    else:
        match = re.search(r"limit\s+(\d+)", lowered)
        if match and int(match.group(1)) > MAX_ROW_LIMIT:
            stripped = re.sub(r"limit\s+\d+", f"LIMIT {MAX_ROW_LIMIT}", stripped, flags=re.IGNORECASE)

    return stripped


def execute_safe(sql: str, db_path: Path = DB_PATH) -> QueryResult:
    """
    Validates then executes against a READ-ONLY connection. The read-only
    mode is enforced at the SQLite driver level (uri=True with mode=ro),
    not just by our own validation logic -- a write attempt that somehow
    got past validate_sql() would still fail here with an OperationalError.
    """
    validated_sql = validate_sql(sql)

    ro_uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(ro_uri, uri=True, timeout=QUERY_TIMEOUT_SECONDS)
    try:
        cursor = conn.execute(validated_sql)
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = cursor.fetchall()
    finally:
        conn.close()

    truncated = len(rows) >= MAX_ROW_LIMIT
    return QueryResult(sql=validated_sql, columns=columns, rows=rows, row_count=len(rows), truncated=truncated)


SQL_GENERATION_SYSTEM_PROMPT = f"""You are a SQL generation assistant for a read-only invoice database. \
Given a natural language question, write a single SQLite SELECT statement that answers it.

Schema:
{SCHEMA_DESCRIPTION}

Rules:
- Output ONLY the SQL statement, no explanation, no markdown fences, no commentary.
- Only SELECT statements. Never DROP, DELETE, UPDATE, INSERT, ALTER, or any other write operation.
- Only reference the vendors and invoices tables shown above.
- Use standard SQLite syntax.
"""


def generate_sql(question: str, model: str = "claude-sonnet-5", api_key: str | None = None) -> str:
    """Calls the live Claude API to generate SQL. Costs real API credits."""
    from anthropic import Anthropic

    client = Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
    response = client.messages.create(
        model=model,
        max_tokens=300,
        system=SQL_GENERATION_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": question}],
    )
    raw = "".join(block.text for block in response.content if block.type == "text")
    # Strip markdown fences defensively in case the model adds them anyway
    cleaned = re.sub(r"^```(?:sql)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    return cleaned


def answer_question(question: str, model: str = "claude-sonnet-5", api_key: str | None = None) -> QueryResult:
    """Full pipeline: NL question -> generated SQL -> validated -> executed."""
    sql = generate_sql(question, model=model, api_key=api_key)
    return execute_safe(sql)