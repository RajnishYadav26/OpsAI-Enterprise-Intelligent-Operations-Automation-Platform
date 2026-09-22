"""
src/pipeline.py

Orchestrates the full Document Intelligence flow:
  raw text -> extraction -> validation -> routing -> anomaly scoring -> logged result

Also maintains a lightweight persistent store of previously processed
invoices (data/processed_invoices.json) so duplicate detection AND
anomaly detection's vendor history both work across separate runs,
not just within a single process.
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
from src.anomaly import AnomalyModel, AnomalyResult
from src.schema import InvoiceExtraction, PipelineResult, RoutingDecision

BASE_DIR = Path(__file__).resolve().parent.parent
STORE_PATH = BASE_DIR / "data" / "processed_invoices.json"
LOG_PATH = BASE_DIR / "logs" / "pipeline_log.jsonl"
MODEL_PATH = BASE_DIR / "models" / "isolation_forest.pkl"


# ---------------------------------------------------------------------------
# Invoice store — persisted prior invoices, used for duplicate detection
# AND as the vendor history anomaly scoring compares against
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

    def for_vendor(self, vendor: str) -> list[InvoiceExtraction]:
        return [inv for inv in self._invoices if inv.vendor.strip().lower() == vendor.strip().lower()]

    def add(self, extraction: InvoiceExtraction) -> None:
        self._invoices.append(extraction)
        self._save()


# ---------------------------------------------------------------------------
# Anomaly model — loaded once, lazily, and reused across calls
# ---------------------------------------------------------------------------

_anomaly_model: AnomalyModel | None = None


def _get_anomaly_model() -> AnomalyModel | None:
    """
    Returns the trained model if it exists on disk, else None.
    Anomaly scoring is treated as optional/best-effort: if no model has
    been trained yet, the pipeline still runs -- it just skips this signal
    rather than crashing the whole document flow.
    """
    global _anomaly_model
    if _anomaly_model is not None:
        return _anomaly_model
    if not MODEL_PATH.exists():
        return None
    model = AnomalyModel()
    model.load(MODEL_PATH)
    _anomaly_model = model
    return model


# ---------------------------------------------------------------------------
# Logging — JSON-safe serialization of Decimal/date for pipeline_log.jsonl
# ---------------------------------------------------------------------------

def _json_default(obj):
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def _log_result(result: PipelineResult, anomaly: AnomalyResult | None, log_path: Path = LOG_PATH) -> None:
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
        "anomaly_score": anomaly.anomaly_score if anomaly else None,
        "anomaly_reasons": anomaly.reasons if anomaly else [],
    }
    with open(log_path, "a") as f:
        f.write(json.dumps(entry, default=_json_default) + "\n")


# ---------------------------------------------------------------------------
# Pipeline entrypoint
# ---------------------------------------------------------------------------

# If an invoice's anomaly score is at or above this, it's escalated to
# human review even if extraction confidence and business rules were fine.
ANOMALY_ESCALATION_THRESHOLD = 0.70


def process_document(
    document_text: str,
    backend: str = "mock",
    store: InvoiceStore | None = None,
) -> tuple[PipelineResult, AnomalyResult | None]:
    """
    Runs the full pipeline on one document's raw text.
    Returns (pipeline_result, anomaly_result). anomaly_result is None if
    no trained model is available yet (Phase 1 still works without Phase 2).
    Raises ExtractionError if the extraction step fails outright.
    """
    store = store or InvoiceStore()
    extractor = get_extractor(backend)

    extraction, confidence = extractor.extract(document_text)

    prior_invoices = store.all()
    validation_result = validate(extraction, prior_invoices=prior_invoices)
    routing_decision, routing_reason = route(confidence, validation_result)

    # --- Anomaly scoring (Phase 2) ---
    anomaly_result: AnomalyResult | None = None
    anomaly_model = _get_anomaly_model()
    if anomaly_model is not None and routing_decision != RoutingDecision.REJECTED:
        vendor_history = store.for_vendor(extraction.vendor)
        anomaly_result = anomaly_model.score(extraction, vendor_history)

        # Escalate: a high anomaly score overrides an auto-process decision.
        # It does NOT override REJECTED (already handled) or downgrade an
        # existing HUMAN_REVIEW -- it can only push toward more scrutiny,
        # never less.
        if (
            routing_decision == RoutingDecision.AUTO_PROCESS
            and anomaly_result.anomaly_score >= ANOMALY_ESCALATION_THRESHOLD
        ):
            routing_decision = RoutingDecision.HUMAN_REVIEW
            routing_reason = (
                f"Escalated from auto-process: anomaly score {anomaly_result.anomaly_score} "
                f">= threshold {ANOMALY_ESCALATION_THRESHOLD} ({'; '.join(anomaly_result.reasons)})"
            )

    result = PipelineResult(
        document_id=str(uuid.uuid4()),
        extraction=extraction,
        confidence=confidence,
        validation=validation_result,
        routing=routing_decision,
        routing_reason=routing_reason,
    )

    if routing_decision != RoutingDecision.REJECTED:
        store.add(extraction)

    _log_result(result, anomaly_result)
    return result, anomaly_result