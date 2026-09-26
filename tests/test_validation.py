"""
tests/test_validation.py

Tests src/validation.py's business rules and duplicate detection —
the layer that doesn't trust the LLM.
"""

from src.schema import InvoiceExtraction
from src.validation import validate, validate_business_rules, check_duplicate


def _invoice(**overrides):
    defaults = dict(
        invoice_number="INV-001", vendor="ABC Supplies", invoice_date="2026-09-20",
        due_date="2026-10-20", currency="NPR", subtotal="100000", tax="13000",
        discount="0", total="113000",
    )
    defaults.update(overrides)
    return InvoiceExtraction(**defaults)


def test_correct_arithmetic_produces_no_business_rule_errors():
    invoice = _invoice()
    issues = validate_business_rules(invoice)
    assert not any(i.severity == "error" for i in issues)


def test_broken_arithmetic_is_caught():
    invoice = _invoice(total="999999")
    issues = validate_business_rules(invoice)
    errors = [i for i in issues if i.severity == "error" and i.field == "total"]
    assert len(errors) == 1


def test_due_date_before_invoice_date_is_an_error():
    invoice = _invoice(invoice_date="2026-09-20", due_date="2026-09-01")
    issues = validate_business_rules(invoice)
    errors = [i for i in issues if i.field == "due_date" and i.severity == "error"]
    assert len(errors) == 1


def test_tax_exceeding_subtotal_is_a_warning_not_an_error():
    invoice = _invoice(subtotal="10000", tax="15000", total="25000")
    issues = validate_business_rules(invoice)
    tax_issues = [i for i in issues if i.field == "tax"]
    assert len(tax_issues) == 1
    assert tax_issues[0].severity == "warning"  # unusual, but not necessarily wrong


def test_exact_duplicate_is_detected():
    original = _invoice()
    resubmit = _invoice()  # identical invoice_number + vendor
    is_dup, issues = check_duplicate(resubmit, [original])
    assert is_dup
    assert any(i.severity == "error" for i in issues)


def test_near_duplicate_same_vendor_amount_and_close_date_is_flagged():
    original = _invoice(invoice_number="INV-001", invoice_date="2026-09-20")
    near_dup = _invoice(invoice_number="INV-999", invoice_date="2026-09-21")  # 1 day later, same amount
    is_dup, issues = check_duplicate(near_dup, [original])
    assert is_dup
    assert any(i.severity == "warning" for i in issues)


def test_different_vendor_same_invoice_number_is_not_a_duplicate():
    original = _invoice(vendor="ABC Supplies")
    different_vendor = _invoice(vendor="XYZ Traders")  # same invoice_number, different vendor
    is_dup, issues = check_duplicate(different_vendor, [original])
    assert not is_dup


def test_same_vendor_different_number_and_far_apart_date_is_not_a_duplicate():
    original = _invoice(invoice_number="INV-001", invoice_date="2026-09-01", total="113000")
    unrelated = _invoice(invoice_number="INV-500", invoice_date="2026-09-25", total="84750")
    is_dup, issues = check_duplicate(unrelated, [original])
    assert not is_dup


def test_full_validate_combines_all_layers():
    invoice = _invoice(total="999999")  # broken arithmetic
    result = validate(invoice, prior_invoices=[])
    assert result.passed_schema is True  # schema already passed via Pydantic construction
    assert result.passed_business_rules is False
    assert result.has_errors is True