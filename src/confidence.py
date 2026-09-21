"""
src/confidence.py

Combines validation results and field confidence into a routing
decision. This is the layer that decides whether a human ever
needs to look at the invoice.

Routing precedence (checked in order, first match wins):
  1. Exact duplicate           -> REJECTED   (never auto-reprocess a paid invoice)
  2. Confidence too low to use -> REJECTED   (garbage in, don't waste reviewer time)
  3. Business rule error       -> HUMAN_REVIEW (arithmetic doesn't hold — needs a human)
  4. Confidence below auto bar -> HUMAN_REVIEW
  5. Any warning-level issue   -> HUMAN_REVIEW
  6. Otherwise                 -> AUTO_PROCESS
"""

from __future__ import annotations

from src.schema import FieldConfidence, ValidationResult, RoutingDecision


# Tunable thresholds — in a real system these would come from config,
# possibly per-vendor or per-amount-band. Kept as module constants here
# so the reasoning is visible and testable.
AUTO_PROCESS_THRESHOLD = 0.90   # overall confidence >= this -> eligible for auto-process
MIN_VIABLE_THRESHOLD = 0.40     # overall confidence < this -> extraction is unusable, reject outright


def route(confidence: FieldConfidence, validation: ValidationResult) -> tuple[RoutingDecision, str]:
    """Returns (decision, human-readable reason)."""
    overall = confidence.overall()

    exact_duplicate_error = any(
        i.field == "invoice_number" and i.severity == "error" and "Exact duplicate" in i.message
        for i in validation.issues
    )
    if exact_duplicate_error:
        return RoutingDecision.REJECTED, "Exact duplicate of a previously processed invoice — not reprocessed automatically"

    if overall < MIN_VIABLE_THRESHOLD:
        return (
            RoutingDecision.REJECTED,
            f"Overall confidence {overall:.2f} is below the minimum viable threshold "
            f"({MIN_VIABLE_THRESHOLD}) — extraction is too unreliable to route to a human; "
            f"document likely needs re-scanning or manual entry",
        )

    if validation.has_errors:
        error_summary = "; ".join(
            f"{i.field}: {i.message}" for i in validation.issues if i.severity == "error"
        )
        return RoutingDecision.HUMAN_REVIEW, f"Business rule validation failed — {error_summary}"

    if overall < AUTO_PROCESS_THRESHOLD:
        return (
            RoutingDecision.HUMAN_REVIEW,
            f"Overall confidence {overall:.2f} is below the auto-process threshold ({AUTO_PROCESS_THRESHOLD})",
        )

    warnings = [i for i in validation.issues if i.severity == "warning"]
    if warnings:
        warning_summary = "; ".join(f"{i.field}: {i.message}" for i in warnings)
        return RoutingDecision.HUMAN_REVIEW, f"Passed all hard checks but has warning(s) — {warning_summary}"

    return (
        RoutingDecision.AUTO_PROCESS,
        f"All validation checks passed and overall confidence {overall:.2f} >= {AUTO_PROCESS_THRESHOLD}",
    )