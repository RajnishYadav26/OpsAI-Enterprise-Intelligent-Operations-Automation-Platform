"""
src/review.py

Manages the human review queue: reads pending items (routing ==
human_review) from pipeline_log.jsonl, and records every reviewer
decision to a separate audit log (data/review_decisions.jsonl).

Design choice: decisions are appended to their own log rather than
mutating pipeline_log.jsonl in place. pipeline_log.jsonl is an
immutable record of what the pipeline decided at processing time;
review_decisions.jsonl is a separate, equally immutable record of
what a human decided afterward. Joining the two gives the full
audit trail without ever rewriting history.
"""

from __future__ import annotations
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_PATH = BASE_DIR / "logs" / "pipeline_log.jsonl"
DECISIONS_PATH = BASE_DIR / "data" / "review_decisions.jsonl"


@dataclass
class ReviewItem:
    document_id: str
    invoice_number: str
    vendor: str
    overall_confidence: float
    routing_reason: str
    issues: list[dict]
    anomaly_score: Optional[float]
    anomaly_reasons: list[str]
    timestamp: str


def _load_log_entries() -> list[dict]:
    if not LOG_PATH.exists():
        return []
    entries = []
    with open(LOG_PATH) as f:
        for line in f:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    return entries


def _load_decisions() -> dict[str, dict]:
    """Returns {document_id: decision_entry} for every document_id that has
    already been decided on -- used to exclude already-reviewed items from
    the pending queue."""
    if not DECISIONS_PATH.exists():
        return {}
    decisions = {}
    with open(DECISIONS_PATH) as f:
        for line in f:
            line = line.strip()
            if line:
                entry = json.loads(line)
                decisions[entry["document_id"]] = entry
    return decisions


def get_pending_reviews() -> list[ReviewItem]:
    """All log entries routed to human_review that don't yet have a decision."""
    entries = _load_log_entries()
    decided_ids = set(_load_decisions().keys())

    pending = []
    for e in entries:
        if e["routing"] != "human_review":
            continue
        if e["document_id"] in decided_ids:
            continue
        pending.append(ReviewItem(
            document_id=e["document_id"],
            invoice_number=e["invoice_number"],
            vendor=e["vendor"],
            overall_confidence=e["overall_confidence"],
            routing_reason=e["routing_reason"],
            issues=e.get("issues", []),
            anomaly_score=e.get("anomaly_score"),
            anomaly_reasons=e.get("anomaly_reasons", []),
            timestamp=e["timestamp"],
        ))
    return pending


def get_review_by_id(document_id: str) -> Optional[ReviewItem]:
    for item in get_pending_reviews():
        if item.document_id == document_id:
            return item
    return None


def record_decision(
    document_id: str,
    decision: str,  # "approved" | "edited" | "rejected"
    reviewer: str = "unknown_reviewer",
    edits: Optional[dict] = None,
    note: Optional[str] = None,
) -> dict:
    """
    Appends a decision record. Every human decision is recorded, per spec
    section 8 -- this is the audit trail, and it's append-only by design.
    """
    if decision not in ("approved", "edited", "rejected"):
        raise ValueError(f"Invalid decision type: {decision}")

    entry = {
        "document_id": document_id,
        "decision": decision,
        "reviewer": reviewer,
        "edits": edits or {},
        "note": note,
        "decided_at": datetime.now(timezone.utc).isoformat() + "Z",
    }

    DECISIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(DECISIONS_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")

    return entry


def get_all_decisions() -> list[dict]:
    return list(_load_decisions().values())