"""
eval/evaluate.py

Runs the full pipeline against the labeled synthetic invoice dataset
and reports benchmark numbers: routing accuracy, automation rate,
and a breakdown of where routing decisions diverged from expectation.

Exit code: 0 if every routing decision matched its expected label and
there were no extraction failures, 1 otherwise. That is what lets CI
fail a build when a change quietly breaks routing behavior.

Run from the opsai/ root: python eval/evaluate.py
"""

from __future__ import annotations
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import process_document, InvoiceStore
from src.extraction import ExtractionError

BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_PATH = BASE_DIR / "data" / "sample_invoices.json"
EVAL_STORE_PATH = BASE_DIR / "data" / "eval_processed_invoices.json"


def load_dataset() -> list[dict]:
    return json.loads(DATASET_PATH.read_text())


def run_evaluation(backend: str = "mock") -> bool:
    """Returns True only if everything matched and nothing failed."""
    if EVAL_STORE_PATH.exists():
        EVAL_STORE_PATH.unlink()
    store = InvoiceStore(path=EVAL_STORE_PATH)

    dataset = load_dataset()
    results = []
    extraction_failures = []

    for item in dataset:
        try:
            result, anomaly = process_document(item["text"], backend=backend, store=store)
            correct = result.routing.value == item["expected_routing"]
            escalated = anomaly is not None and "Escalated from auto-process" in result.routing_reason
            results.append({
                "id": item["id"],
                "note": item["note"],
                "expected": item["expected_routing"],
                "actual": result.routing.value,
                "correct": correct,
                "escalated_by_anomaly": escalated,
                "overall_confidence": round(result.confidence.overall(), 3),
                "anomaly_score": anomaly.anomaly_score if anomaly else None,
                "reason": result.routing_reason,
            })
        except ExtractionError as e:
            extraction_failures.append({"id": item["id"], "error": str(e)})

    total = len(dataset)
    evaluated = len(results)
    correct_count = sum(1 for r in results if r["correct"])
    routing_accuracy = correct_count / evaluated if evaluated else 0.0

    routing_counts = {"auto_process": 0, "human_review": 0, "rejected": 0}
    for r in results:
        routing_counts[r["actual"]] += 1
    automation_rate = routing_counts["auto_process"] / evaluated if evaluated else 0.0
    anomaly_escalations = sum(1 for r in results if r["escalated_by_anomaly"])

    print("=" * 70)
    print("OpsAI Document Intelligence — Evaluation Report (Phase 1 + 2)")
    print("=" * 70)
    print(f"Backend:                 {backend}")
    print(f"Documents in dataset:    {total}")
    print(f"Extraction failures:     {len(extraction_failures)}")
    print(f"Documents evaluated:     {evaluated}")
    print()
    print(f"Routing accuracy:        {correct_count}/{evaluated} = {routing_accuracy:.1%}")
    print(f"Anomaly-driven escalations: {anomaly_escalations}")
    print()
    print("Routing distribution:")
    print(f"  Auto-processed:        {routing_counts['auto_process']}  ({automation_rate:.1%} automation rate)")
    print(f"  Sent to human review:  {routing_counts['human_review']}")
    print(f"  Rejected:              {routing_counts['rejected']}")
    print()

    mismatches = [r for r in results if not r["correct"]]
    if mismatches:
        print("-" * 70)
        print(f"MISMATCHES ({len(mismatches)}) — routing did not match expected label:")
        print("-" * 70)
        for r in mismatches:
            flag = " [ANOMALY ESCALATION]" if r["escalated_by_anomaly"] else ""
            print(f"  [{r['id']}] expected={r['expected']} actual={r['actual']}{flag}")
            print(f"      note: {r['note']}")
            print(f"      reason: {r['reason']}")
            print()
    else:
        print("No mismatches — all routing decisions matched expected labels.")

    if extraction_failures:
        print("-" * 70)
        print(f"EXTRACTION FAILURES ({len(extraction_failures)}):")
        print("-" * 70)
        for f in extraction_failures:
            print(f"  [{f['id']}] {f['error']}")

    print("=" * 70)

    return not mismatches and not extraction_failures


if __name__ == "__main__":
    ok = run_evaluation(backend="mock")
    sys.exit(0 if ok else 1)