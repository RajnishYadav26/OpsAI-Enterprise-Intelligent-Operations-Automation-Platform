"""
train_and_test_anomaly.py

Trains the Isolation Forest on the synthetic vendor history, saves
the model, then scores a few example invoices to sanity-check it.

Run: python train_and_test_anomaly.py
"""

from src.anomaly import AnomalyModel
from src.schema import InvoiceExtraction

# --- Train ---
model = AnomalyModel()
stats = model.train()
print("=== Training complete ===")
for k, v in stats.items():
    print(f"{k}: {v}")

model.save()
print("\nModel saved to models/isolation_forest.pkl")

# --- Score a few example cases ---
print("\n=== Scoring examples ===")

history = [
    InvoiceExtraction(
        invoice_number=f"H-{i}", vendor="ABC Supplies",
        invoice_date=f"2026-0{i}-01", currency="NPR",
        subtotal=str(170000 + i * 2000), tax=str(int((170000 + i * 2000) * 0.13)),
        total=str(int((170000 + i * 2000) * 1.13)),
    )
    for i in range(1, 7)
]

normal_invoice = InvoiceExtraction(
    invoice_number="INV-900", vendor="ABC Supplies", invoice_date="2026-09-01",
    currency="NPR", subtotal="182000", tax="23660", total="205660",
)
result_normal = model.score(normal_invoice, history)
print(f"\nNormal invoice -> anomaly_score={result_normal.anomaly_score}")
for r in result_normal.reasons:
    print(f"  - {r}")

anomaly_invoice = InvoiceExtraction(
    invoice_number="INV-901", vendor="ABC Supplies", invoice_date="2026-09-02",
    currency="NPR", subtotal="1400000", tax="100000", total="1500000",
)
result_anomaly = model.score(anomaly_invoice, history)
print(f"\nAnomalous invoice (amount spike) -> anomaly_score={result_anomaly.anomaly_score}")
for r in result_anomaly.reasons:
    print(f"  - {r}")

tax_anomaly_invoice = InvoiceExtraction(
    invoice_number="INV-902", vendor="ABC Supplies", invoice_date="2026-09-03",
    currency="NPR", subtotal="180000", tax="90000", total="270000",
)
result_tax = model.score(tax_anomaly_invoice, history)
print(f"\nAnomalous invoice (unusual tax ratio) -> anomaly_score={result_tax.anomaly_score}")
for r in result_tax.reasons:
    print(f"  - {r}")