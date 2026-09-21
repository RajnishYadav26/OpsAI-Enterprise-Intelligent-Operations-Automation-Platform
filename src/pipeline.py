"""
src/pipeline.py

Orchestrates the full Document Intelligence flow:
  raw text -> extraction -> validation -> routing -> logged result

Also maintains a lightweight persistent store of previously processed
invoices (data/processed_invoices.json) so duplicate detection works
across separate runs, not just within a single process.
"""

from __future__ import annotations
import json
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from src.extraction import get_extractor, ExtractionError
from src.validation import validate
from src.confidence import route
from src.schema import InvoiceExtraction, PipelineResult, RoutingDecision

BASE_DIR = Path(__file__).resolve().parent.parent
STORE_PATH = BASE_DIR / "data" / "processed_invoices.json"
LOG_PATH = BASE_DIR / "logs" / "pipeline_log.jsonl"


# ---------------------------------------------------------------------------
# Invoice store — persisted prior invoices, used for duplicate detection
# ---------------------------------------------------------------------------

class InvoiceStore:
    def __init__(self, path: Path = STORE_PATH):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._invoices: list[InvoiceExtraction] = self._load()

    def _load(self) -> list[InvoiceExtraction]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text())
        return [InvoiceExtraction(**item) for item in raw]

    def _save(self) -> None:
        raw = [json.loads(inv.model_dump_json()) for inv in self._invoices]
        self.path.write_text(json.dumps(raw, indent=2, default=str))

    def all(self) -> list[InvoiceExtraction]:
        return list(self._invoices)

    def add(self, extraction: InvoiceExtraction) -> None:
        self._invoices.append(extraction)
        self._save()


# ---------------------------------------------------------------------------
# Logging — JSON-safe serialization of Decimal/date for pipeline_log.jsonl
# ---------------------------------------------------------------------------

def _json_default(obj):
    if isinstance(obj, (Decimal,)):
        return str(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def _log_result(result: PipelineResult, log_path: Path = LOG_PATH) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "document_id": result.document_id,
        "invoice_number": result.extraction.invoice_number,
        "vendor": result.extraction.vendor,
        "overall_confidence": round(result.confidence.overall(), 4),
        "routing": result.routing.value,
        "routing_reason": result.routing_reason,
        "issue_count": len(result.validation.issues),
        "issues": [i.model_dump() for i in result.validation.issues],
    }
    with open(log_path, "a") as f:
        f.write(json.dumps(entry, default=_json_default) + "\n")


# ---------------------------------------------------------------------------
# Pipeline entrypoint
# ---------------------------------------------------------------------------

def process_document(
    document_text: str,
    backend: str = "mock",
    store: InvoiceStore | None = None,
) -> PipelineResult:
    """
    Runs the full pipeline on one document's raw text.
    Raises ExtractionError if the extraction step fails outright
    (e.g. required fields genuinely absent from the text).
    """
    store = store or InvoiceStore()
    extractor = get_extractor(backend)

    extraction, confidence = extractor.extract(document_text)

    prior_invoices = store.all()
    validation_result = validate(extraction, prior_invoices=prior_invoices)
    routing_decision, routing_reason = route(confidence, validation_result)

    result = PipelineResult(
        document_id=str(uuid.uuid4()),
        extraction=extraction,
        confidence=confidence,
        validation=validation_result,
        routing=routing_decision,
        routing_reason=routing_reason,
    )

    # Only persist non-rejected invoices — a REJECTED duplicate shouldn't
    # be re-added (it's already in the store), and a REJECTED low-confidence
    # garbage extraction shouldn't pollute future duplicate checks either.
    if routing_decision != RoutingDecision.REJECTED:
        store.add(extraction)

    _log_result(result)
    return result