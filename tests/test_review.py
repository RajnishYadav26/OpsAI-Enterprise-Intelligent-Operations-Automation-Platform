"""
tests/test_review.py

Tests src/review.py's pending queue and decision audit trail, using
the isolated_review_env fixture (conftest.py) so these tests never
touch your real logs/pipeline_log.jsonl or data/review_decisions.jsonl.
"""

import json

from src.review import get_pending_reviews, record_decision, get_review_by_id, get_all_decisions


def _write_log_entries(log_path, entries):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "w") as f:
        for entry in entries:
            f.write(json.dumps(entry) + "\n")


SAMPLE_ENTRIES = [
    {
        "timestamp": "2026-09-22T08:00:00Z", "document_id": "doc-auto", "invoice_number": "INV-001",
        "vendor": "ABC Supplies", "overall_confidence": 0.95, "routing": "auto_process",
        "routing_reason": "clean", "issue_count": 0, "issues": [], "anomaly_score": 0.2, "anomaly_reasons": [],
    },
    {
        "timestamp": "2026-09-22T09:00:00Z", "document_id": "doc-review-1", "invoice_number": "INV-002",
        "vendor": "XYZ Traders", "overall_confidence": 0.95, "routing": "human_review",
        "routing_reason": "Business rule validation failed", "issue_count": 1,
        "issues": [{"field": "total", "severity": "error", "message": "mismatch"}],
        "anomaly_score": 0.4, "anomaly_reasons": [],
    },
    {
        "timestamp": "2026-09-22T10:00:00Z", "document_id": "doc-review-2", "invoice_number": "INV-003",
        "vendor": "Everest Hardware", "overall_confidence": 0.95, "routing": "human_review",
        "routing_reason": "Escalated from auto-process: anomaly score 0.85", "issue_count": 0,
        "issues": [], "anomaly_score": 0.85, "anomaly_reasons": ["amount spike"],
    },
]


def test_pending_reviews_excludes_auto_processed_items(isolated_review_env):
    fake_log, _ = isolated_review_env
    _write_log_entries(fake_log, SAMPLE_ENTRIES)

    pending = get_pending_reviews()
    assert len(pending) == 2
    ids = {item.document_id for item in pending}
    assert "doc-auto" not in ids
    assert "doc-review-1" in ids
    assert "doc-review-2" in ids


def test_approving_an_item_removes_it_from_the_pending_queue(isolated_review_env):
    fake_log, _ = isolated_review_env
    _write_log_entries(fake_log, SAMPLE_ENTRIES)

    record_decision("doc-review-1", "approved", reviewer="test_reviewer", note="looks fine")

    pending = get_pending_reviews()
    ids = {item.document_id for item in pending}
    assert "doc-review-1" not in ids
    assert "doc-review-2" in ids  # untouched


def test_decision_audit_trail_records_reviewer_and_note(isolated_review_env):
    fake_log, _ = isolated_review_env
    _write_log_entries(fake_log, SAMPLE_ENTRIES)

    record_decision("doc-review-2", "rejected", reviewer="test_reviewer", note="confirmed fraudulent")

    decisions = get_all_decisions()
    assert len(decisions) == 1
    assert decisions[0]["document_id"] == "doc-review-2"
    assert decisions[0]["decision"] == "rejected"
    assert decisions[0]["reviewer"] == "test_reviewer"
    assert decisions[0]["note"] == "confirmed fraudulent"


def test_invalid_decision_type_is_rejected(isolated_review_env):
    fake_log, _ = isolated_review_env
    _write_log_entries(fake_log, SAMPLE_ENTRIES)

    try:
        record_decision("doc-review-1", "maybe", reviewer="test_reviewer")
        assert False, "should have raised ValueError for invalid decision type"
    except ValueError:
        pass


def test_get_review_by_id_returns_none_for_already_decided_item(isolated_review_env):
    fake_log, _ = isolated_review_env
    _write_log_entries(fake_log, SAMPLE_ENTRIES)

    record_decision("doc-review-1", "approved", reviewer="test_reviewer")

    assert get_review_by_id("doc-review-1") is None
    assert get_review_by_id("doc-review-2") is not None