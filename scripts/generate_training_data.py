"""
scripts/generate_training_data.py

Generates a synthetic vendor invoice history: mostly normal invoices
clustered around each vendor's typical amount, plus a small number of
deliberately injected anomalies (amount spikes, unusual tax ratios,
frequency bursts). Anomalies are labeled ONLY for evaluation purposes
after training — the Isolation Forest itself is unsupervised and never
sees these labels.

Run from opsai/ root: python scripts/generate_training_data.py
Output: data/vendor_invoice_history.json
"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

random.seed(42)  # reproducible dataset

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = BASE_DIR / "data" / "vendor_invoice_history.json"

VENDORS = [
    {"name": "ABC Supplies", "typical_amount": 180000, "tax_rate": 0.13},
    {"name": "XYZ Traders", "typical_amount": 45000, "tax_rate": 0.13},
    {"name": "Everest Hardware", "typical_amount": 62000, "tax_rate": 0.13},
    {"name": "Himalayan Traders", "typical_amount": 95000, "tax_rate": 0.13},
    {"name": "Sagarmatha Textiles", "typical_amount": 55000, "tax_rate": 0.13},
]

START_DATE = date(2026, 1, 1)
NORMAL_INVOICES_PER_VENDOR = 18
ANOMALIES_PER_VENDOR = 2  # roughly 10% anomaly rate — realistic for a demo dataset


def make_invoice(inv_id, vendor_name, invoice_date, subtotal, tax_rate, is_anomaly, anomaly_type=None):
    tax = round(subtotal * tax_rate, 2)
    total = round(subtotal + tax, 2)
    return {
        "invoice_number": f"INV-{inv_id:05d}",
        "vendor": vendor_name,
        "invoice_date": invoice_date.isoformat(),
        "subtotal": subtotal,
        "tax": tax,
        "discount": 0,
        "total": total,
        "is_anomaly": is_anomaly,       # evaluation label only, not used in training
        "anomaly_type": anomaly_type,   # None for normal invoices
    }


def generate():
    records = []
    inv_id = 1

    for vendor in VENDORS:
        typical = vendor["typical_amount"]
        tax_rate = vendor["tax_rate"]

        # Normal invoices: small random variation around the vendor's typical amount,
        # spread roughly evenly across the year (one every ~15-20 days)
        current_date = START_DATE
        for _ in range(NORMAL_INVOICES_PER_VENDOR):
            variation = random.uniform(-0.08, 0.08)  # +/- 8% of typical amount
            subtotal = round(typical * (1 + variation), 2)
            records.append(make_invoice(inv_id, vendor["name"], current_date, subtotal, tax_rate, is_anomaly=False))
            inv_id += 1
            current_date += timedelta(days=random.randint(14, 21))

        # Anomalies: mix of amount spikes and unusual tax ratios, injected at random points
        for _ in range(ANOMALIES_PER_VENDOR):
            anomaly_type = random.choice(["amount_spike", "unusual_tax_ratio"])
            anomaly_date = START_DATE + timedelta(days=random.randint(0, 340))

            if anomaly_type == "amount_spike":
                # 6x-10x the vendor's typical amount — a genuine outlier
                subtotal = round(typical * random.uniform(6, 10), 2)
                records.append(make_invoice(inv_id, vendor["name"], anomaly_date, subtotal, tax_rate, is_anomaly=True, anomaly_type=anomaly_type))
            else:
                # Normal amount, but tax rate wildly off (e.g. mischarged or fraudulent tax line)
                subtotal = round(typical * random.uniform(0.9, 1.1), 2)
                weird_tax_rate = random.uniform(0.35, 0.55)  # way above the normal 13%
                tax = round(subtotal * weird_tax_rate, 2)
                total = round(subtotal + tax, 2)
                records.append({
                    "invoice_number": f"INV-{inv_id:05d}",
                    "vendor": vendor["name"],
                    "invoice_date": anomaly_date.isoformat(),
                    "subtotal": subtotal,
                    "tax": tax,
                    "discount": 0,
                    "total": total,
                    "is_anomaly": True,
                    "anomaly_type": anomaly_type,
                })
            inv_id += 1

    # Sort each vendor's invoices by date so "history" reads chronologically
    records.sort(key=lambda r: (r["vendor"], r["invoice_date"]))
    return records


if __name__ == "__main__":
    records = generate()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(records, indent=2))

    total = len(records)
    anomalies = sum(1 for r in records if r["is_anomaly"])
    print(f"Generated {total} invoices across {len(VENDORS)} vendors")
    print(f"  Normal:    {total - anomalies}")
    print(f"  Anomalies: {anomalies} ({anomalies/total:.1%})")
    print(f"Saved to {OUTPUT_PATH}")