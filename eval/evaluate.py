"""
eval/evaluate.py

Runs the full pipeline against the labeled synthetic invoice dataset
and reports benchmark numbers: routing accuracy, automation rate,
and a breakdown of where routing decisions diverged from expectation.

Run from the opsai/ root: python eval/evaluate.py
"""

from __future__ import annotations
import json
import sys
from pathlib import Path

# Allow running this script directly (python eval/evaluate.py) by adding
# the project root to sys.path, since it lives in a subfolder.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import process_document, InvoiceStore
from src.extraction import ExtractionError

BASE_DIR = Path(__file__).resolve().parent.parent
DATASET_PATH = BASE_DIR / "data" / "sample_invoices.json"
EVAL_STORE_PATH = BASE_DIR / "data" / "eval_processed_invoices.json"


def load_dataset() -> list[dict]:
    return json.loads(DATASET_PATH.read_text())


def run_evaluation(backend: str = "mock") -> None:
    # Fresh store for each eval run, so results are reproducible and don't
    # get contaminated by invoices you processed manually while testing.
    if EVAL_STORE_PATH.exists():
        EVAL_STORE_PATH.unlink()
    store = InvoiceStore(path=EVAL_STORE_PATH)

    dataset = load_dataset()
    results = []
    extraction_failures = []

    for item in dataset:
        try:
            result = process_document(item["text"], backend=backend, store=store)
            correct = result.routing.value == item["expected_routing"]
            results.append({
                "id": item["id"],
                "note": item["note"],
                "expected": item["expected_routing"],
                "actual": result.routing.value,
                "correct": correct,
                "overall_confidence": round(result.confidence.overall(), 3),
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

    print("=" * 70)
    print("OpsAI Document Intelligence — Evaluation Report")
    print("=" * 70)
    print(f"Backend:                 {backend}")
    print(f"Documents in dataset:    {total}")
    print(f"Extraction failures:     {len(extraction_failures)}")
    print(f"Documents evaluated:     {evaluated}")
    print()
    print(f"Routing accuracy:        {correct_count}/{evaluated} = {routing_accuracy:.1%}")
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
            print(f"  [{r['id']}] expected={r['expected']} actual={r['actual']}")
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


if __name__ == "__main__":
    run_evaluation(backend="mock")