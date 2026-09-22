"""
test_pipeline.py

Runs the full pipeline (extraction -> validation -> routing -> anomaly
scoring -> logging) on two invoices: a fresh one, then an exact resubmit
of the same invoice to confirm duplicate detection still works with the
Phase 2 changes.

Run: python test_pipeline.py
"""

from src.pipeline import process_document

text1 = """
Invoice: INV-900
Vendor: Himalayan Traders
Invoice Date: 2026-09-18
Due Date: 2026-10-18
Currency: NPR
Subtotal: 50000
Tax: 6500
Discount: 0
Total: 56500
"""

result1, anomaly1 = process_document(text1, backend="mock")
print(f"Run 1: {result1.routing.value} -- {result1.routing_reason}")
if anomaly1:
    print(f"  anomaly_score={anomaly1.anomaly_score}  reasons={anomaly1.reasons}")
else:
    print("  (no anomaly model loaded)")

# Process the SAME invoice again -> should be flagged as a duplicate
result2, anomaly2 = process_document(text1, backend="mock")
print(f"\nRun 2 (resubmit): {result2.routing.value} -- {result2.routing_reason}")
if anomaly2:
    print(f"  anomaly_score={anomaly2.anomaly_score}  reasons={anomaly2.reasons}")
else:
    print("  (no anomaly model loaded -- expected, since duplicates are rejected before scoring)")

print("\nCheck logs/pipeline_log.jsonl for the persisted output, including anomaly_score.")