"""
tests/test_confidence.py

Tests src/confidence.py's routing precedence — the six-way decision
tree that determines auto_process / human_review / rejected. This is
the most interview-defensible logic in the whole project, so it gets
one test per precedence branch, in the exact order they're checked.
"""

from src.schema import FieldConfidence, ValidationResult, ValidationIssue, RoutingDecision
from src.confidence import route, AUTO_PROCESS_THRESHOLD, MIN_VIABLE_THRESHOLD


def _confidence(overall_target: float) -> FieldConfidence:
    """Builds a FieldConfidence whose .overall() lands near the target value."""
    return FieldConfidence(
        invoice_number=overall_target, vendor=overall_target, invoice_date=overall_target,
        subtotal=overall_target, tax=overall_target, total=overall_target,
    )


def test_exact_duplicate_is_rejected_regardless_of_confidence():
    high_conf = _confidence(0.98)
    validation = ValidationResult(
        passed_schema=True, passed_business_rules=True, is_duplicate=True,
        issues=[ValidationIssue(field="invoice_number", severity="error", message="Exact duplicate of prior invoice INV-001")],
    )
    decision, reason = route(high_conf, validation)
    assert decision == RoutingDecision.REJECTED
    assert "duplicate" in reason.lower()


def test_very_low_confidence_is_rejected_even_with_no_errors():
    low_conf = _confidence(MIN_VIABLE_THRESHOLD - 0.1)
    validation = ValidationResult(passed_schema=True, passed_business_rules=True, is_duplicate=False, issues=[])
    decision, reason = route(low_conf, validation)
    assert decision == RoutingDecision.REJECTED
    assert "confidence" in reason.lower()


def test_business_rule_error_forces_human_review_even_with_high_confidence():
    high_conf = _confidence(0.98)
    validation = ValidationResult(
        passed_schema=True, passed_business_rules=False, is_duplicate=False,
        issues=[ValidationIssue(field="total", severity="error", message="arithmetic mismatch")],
    )
    decision, reason = route(high_conf, validation)
    assert decision == RoutingDecision.HUMAN_REVIEW
    assert "business rule" in reason.lower()


def test_mid_confidence_below_auto_threshold_goes_to_human_review():
    mid_conf = _confidence(AUTO_PROCESS_THRESHOLD - 0.1)
    validation = ValidationResult(passed_schema=True, passed_business_rules=True, is_duplicate=False, issues=[])
    decision, reason = route(mid_conf, validation)
    assert decision == RoutingDecision.HUMAN_REVIEW
    assert "threshold" in reason.lower()


def test_warning_only_issue_forces_human_review_despite_high_confidence():
    high_conf = _confidence(0.98)
    validation = ValidationResult(
        passed_schema=True, passed_business_rules=True, is_duplicate=False,
        issues=[ValidationIssue(field="tax", severity="warning", message="unusual ratio")],
    )
    decision, reason = route(high_conf, validation)
    assert decision == RoutingDecision.HUMAN_REVIEW
    assert "warning" in reason.lower()


def test_clean_high_confidence_invoice_is_auto_processed():
    high_conf = _confidence(0.98)
    validation = ValidationResult(passed_schema=True, passed_business_rules=True, is_duplicate=False, issues=[])
    decision, reason = route(high_conf, validation)
    assert decision == RoutingDecision.AUTO_PROCESS
    assert "passed" in reason.lower()


def test_precedence_duplicate_beats_business_rule_error():
    """
    An invoice that is BOTH an exact duplicate AND has a business rule
    error should still be REJECTED (duplicate check comes first in the
    precedence order), not HUMAN_REVIEW.
    """
    high_conf = _confidence(0.98)
    validation = ValidationResult(
        passed_schema=True, passed_business_rules=False, is_duplicate=True,
        issues=[
            ValidationIssue(field="invoice_number", severity="error", message="Exact duplicate of prior invoice INV-001"),
            ValidationIssue(field="total", severity="error", message="arithmetic mismatch"),
        ],
    )
    decision, _ = route(high_conf, validation)
    assert decision == RoutingDecision.REJECTED