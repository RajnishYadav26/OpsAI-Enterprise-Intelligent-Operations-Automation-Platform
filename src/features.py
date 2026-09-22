"""
src/features.py

Turns a raw invoice + its vendor's history into the numeric feature
vector the anomaly model scores. Kept separate from anomaly.py so
the feature logic is testable without scikit-learn installed.
"""

from __future__ import annotations
from dataclasses import dataclass
from statistics import mean, pstdev

from src.schema import InvoiceExtraction


@dataclass
class InvoiceFeatures:
    invoice_amount: float
    vendor_average: float
    vendor_stdev: float
    amount_zscore: float          # how many std-devs this invoice is from the vendor's average
    invoice_frequency: float      # invoices from this vendor per 30 days, based on history span
    tax_ratio: float              # tax / subtotal, 0 if subtotal is 0
    vendor_invoice_count: int     # how many prior invoices exist for this vendor (0 = brand new vendor)

    def as_vector(self) -> list[float]:
        """Feature order the model is trained/scored on — order matters, keep stable."""
        return [
            self.invoice_amount,
            self.amount_zscore,
            self.invoice_frequency,
            self.tax_ratio,
            float(self.vendor_invoice_count),
        ]


def compute_features(
    invoice: InvoiceExtraction,
    vendor_history: list[InvoiceExtraction],
) -> InvoiceFeatures:
    """
    vendor_history: prior invoices from the SAME vendor only (caller filters).
    Does not include `invoice` itself.
    """
    amount = float(invoice.total)
    count = len(vendor_history)

    if count == 0:
        # Brand new vendor — no baseline to compare against. Use the invoice's
        # own amount as a neutral baseline so z-score comes out at 0 rather
        # than exploding on a division by zero; frequency is unknown -> 0.
        vendor_avg = amount
        vendor_std = 0.0
        zscore = 0.0
        frequency = 0.0
    else:
        amounts = [float(inv.total) for inv in vendor_history]
        vendor_avg = mean(amounts)
        vendor_std = pstdev(amounts) if count > 1 else 0.0
        zscore = (amount - vendor_avg) / vendor_std if vendor_std > 0 else 0.0

        dates = [inv.invoice_date for inv in vendor_history]
        span_days = (max(dates) - min(dates)).days if count > 1 else 30
        span_days = max(span_days, 1)  # avoid divide-by-zero on same-day invoices
        frequency = (count / span_days) * 30.0  # invoices per 30-day window

    subtotal = float(invoice.subtotal)
    tax_ratio = float(invoice.tax) / subtotal if subtotal > 0 else 0.0

    return InvoiceFeatures(
        invoice_amount=amount,
        vendor_average=vendor_avg,
        vendor_stdev=vendor_std,
        amount_zscore=zscore,
        invoice_frequency=frequency,
        tax_ratio=tax_ratio,
        vendor_invoice_count=count,
    )