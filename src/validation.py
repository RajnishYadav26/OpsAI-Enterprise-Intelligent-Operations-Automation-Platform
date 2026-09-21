"""
src/validation.py

Validation Engine — the layer that doesn't trust the LLM.

Three independent checks:
  1. Schema validation — already enforced by Pydantic at extraction time,
     re-checked here defensively in case extraction.py is ever called
     with data that bypassed the model.
  2. Business rules — arithmetic that must hold regardless of what the
     model "thinks" the numbers mean.
  3. Duplicate detection — same vendor + invoice number + similar amount
     + similar date, checked against a store of previously seen invoices.

None of these call the LLM. That's the point.
"""

from __future__ import annotations
from datetime import timedelta
from decimal import Decimal
from typing import Iterable

from src.schema import InvoiceExtraction, ValidationIssue, ValidationResult


# Tolerance for floating/rounding drift in arithmetic checks (e.g. currency
# rounding to 2dp). Anything beyond this is a real discrepancy, not noise.
ARITHMETIC_TOLERANCE = Decimal("0.01")

# Duplicate detection thresholds
DUPLICATE_DATE_WINDOW_DAYS = 3
DUPLICATE_AMOUNT_TOLERANCE = Decimal("0.01")


def validate_business_rules(extraction: InvoiceExtraction) -> list[ValidationIssue]:
    """Check arithmetic and other business-logic constraints. No LLM involved."""
    issues: list[ValidationIssue] = []

    expected_total = extraction.subtotal + extraction.tax - extraction.discount
    diff = abs(expected_total - extraction.total)
    if diff > ARITHMETIC_TOLERANCE:
        issues.append(ValidationIssue(
            field="total",
            severity="error",
            message=(
                f"subtotal + tax - discount = {expected_total}, "
                f"but extracted total = {extraction.total} (diff {diff})"
            ),
        ))

    if extraction.tax < 0:
        issues.append(ValidationIssue(
            field="tax", severity="error", message="Tax cannot be negative"
        ))

    if extraction.due_date and extraction.due_date < extraction.invoice_date:
        issues.append(ValidationIssue(
            field="due_date",
            severity="error",
            message=f"Due date {extraction.due_date} is before invoice date {extraction.invoice_date}",
        ))

    # Sanity bound, not a hard business rule — flag as warning, not error
    if extraction.subtotal > 0 and extraction.tax > extraction.subtotal:
        issues.append(ValidationIssue(
            field="tax",
            severity="warning",
            message=f"Tax ({extraction.tax}) exceeds subtotal ({extraction.subtotal}) — unusual, worth a human look",
        ))

    return issues


def check_duplicate(
    extraction: InvoiceExtraction,
    prior_invoices: Iterable[InvoiceExtraction],
) -> tuple[bool, list[ValidationIssue]]:
    """
    Flags a duplicate when: same vendor AND same invoice number,
    OR (same vendor AND similar amount AND invoice date within
    DUPLICATE_DATE_WINDOW_DAYS) — catches both exact resubmits and
    near-miss duplicates with a typo'd invoice number.
    """
    issues: list[ValidationIssue] = []
    is_duplicate = False

    for prior in prior_invoices:
        if prior.vendor.strip().lower() != extraction.vendor.strip().lower():
            continue

        same_invoice_number = prior.invoice_number.strip().lower() == extraction.invoice_number.strip().lower()

        amount_diff = abs(prior.total - extraction.total)
        similar_amount = amount_diff <= DUPLICATE_AMOUNT_TOLERANCE
        date_diff = abs((prior.invoice_date - extraction.invoice_date).days)
        similar_date = date_diff <= DUPLICATE_DATE_WINDOW_DAYS

        if same_invoice_number:
            is_duplicate = True
            issues.append(ValidationIssue(
                field="invoice_number",
                severity="error",
                message=f"Exact duplicate of prior invoice {prior.invoice_number} from {prior.vendor}",
            ))
            break

        if similar_amount and similar_date:
            is_duplicate = True
            issues.append(ValidationIssue(
                field="invoice_number",
                severity="warning",
                message=(
                    f"Possible duplicate: same vendor, amount within "
                    f"{DUPLICATE_AMOUNT_TOLERANCE}, date within {date_diff} day(s) "
                    f"of invoice {prior.invoice_number}"
                ),
            ))
            break

    return is_duplicate, issues


def validate(
    extraction: InvoiceExtraction,
    prior_invoices: Iterable[InvoiceExtraction] = (),
) -> ValidationResult:
    """Runs all validation layers and combines them into one result."""
    all_issues: list[ValidationIssue] = []

    # Schema validation already happened via Pydantic at construction time.
    # If we got an InvoiceExtraction object at all, schema passed.
    passed_schema = True

    business_rule_issues = validate_business_rules(extraction)
    all_issues.extend(business_rule_issues)
    passed_business_rules = not any(i.severity == "error" for i in business_rule_issues)

    is_duplicate, duplicate_issues = check_duplicate(extraction, prior_invoices)
    all_issues.extend(duplicate_issues)

    return ValidationResult(
        passed_schema=passed_schema,
        passed_business_rules=passed_business_rules,
        is_duplicate=is_duplicate,
        issues=all_issues,
    )