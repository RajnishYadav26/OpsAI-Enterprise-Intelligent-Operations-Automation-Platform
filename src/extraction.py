"""
src/extraction.py

Extracts structured invoice data + per-field confidence from raw
document text. Two backends:
  - LiveExtractor: calls the Claude API, asks for strict JSON output
  - MockExtractor: offline, regex/keyword-based, for dev/testing

The LLM's job is ONLY extraction. It never decides validity or
routing — that's validation.py and confidence.py's job.
"""

from __future__ import annotations
import json
import os
import re
from abc import ABC, abstractmethod
from decimal import Decimal, InvalidOperation
from typing import Optional

from src.schema import InvoiceExtraction, FieldConfidence, LineItem


class ExtractionError(Exception):
    """Raised when extraction fails validation or the model output is unusable."""


class BaseExtractor(ABC):
    @abstractmethod
    def extract(self, document_text: str) -> tuple[InvoiceExtraction, FieldConfidence]:
        """Returns (extraction, confidence). Raises ExtractionError on failure."""


# ---------------------------------------------------------------------------
# LIVE BACKEND — Claude API
# ---------------------------------------------------------------------------

EXTRACTION_SYSTEM_PROMPT = """You are a document extraction engine. You extract \
structured invoice data from raw text. You do NOT validate, judge, or decide \
anything about business correctness — you only extract what is written.

Return ONLY a single JSON object, no markdown fences, no commentary, in this \
exact shape:

{
  "invoice_number": "<string>",
  "vendor": "<string>",
  "invoice_date": "<YYYY-MM-DD>",
  "due_date": "<YYYY-MM-DD or null>",
  "currency": "<3-letter code>",
  "subtotal": "<number as string>",
  "tax": "<number as string>",
  "discount": "<number as string, 0 if none>",
  "total": "<number as string>",
  "line_items": [
    {"description": "<string>", "quantity": <number>, "unit_price": "<string>", "line_total": "<string>"}
  ],
  "confidence": {
    "invoice_number": <0.0-1.0>,
    "vendor": <0.0-1.0>,
    "invoice_date": <0.0-1.0>,
    "subtotal": <0.0-1.0>,
    "tax": <0.0-1.0>,
    "total": <0.0-1.0>
  }
}

Confidence reflects how clearly and unambiguously the value appears in the \
source text — NOT whether the numbers are correct or make sense. If a field \
is genuinely missing or illegible, still return your best guess and set its \
confidence low (below 0.5).
"""


class LiveExtractor(BaseExtractor):
    def __init__(self, model: str = "claude-sonnet-5", api_key: Optional[str] = None):
        from anthropic import Anthropic  # imported lazily so mock mode has no hard dependency
        self.client = Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
        self.model = model

    def extract(self, document_text: str) -> tuple[InvoiceExtraction, FieldConfidence]:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=1500,
            system=EXTRACTION_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": document_text}],
        )
        raw_text = "".join(
            block.text for block in response.content if block.type == "text"
        )
        return _parse_llm_json(raw_text)


def _parse_llm_json(raw_text: str) -> tuple[InvoiceExtraction, FieldConfidence]:
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw_text.strip(), flags=re.MULTILINE).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ExtractionError(f"Model did not return valid JSON: {e}") from e

    conf_data = data.pop("confidence", None)
    if conf_data is None:
        raise ExtractionError("Model response missing 'confidence' block")

    try:
        extraction = InvoiceExtraction(**data)
        confidence = FieldConfidence(**conf_data)
    except Exception as e:  # pydantic ValidationError, decimal errors, etc.
        raise ExtractionError(f"Extraction failed schema validation: {e}") from e

    return extraction, confidence


# ---------------------------------------------------------------------------
# MOCK BACKEND — offline, deterministic, for dev/testing/eval
# ---------------------------------------------------------------------------

class MockExtractor(BaseExtractor):
    """
    Regex/keyword extraction over a constrained synthetic invoice format.
    Deliberately simple — its purpose is pipeline development and
    evaluation harness testing without API cost, not extraction accuracy.
    """

    PATTERNS = {
        "invoice_number": r"Invoice\s*#?:?\s*([A-Z]{2,5}-?\d{3,8})",
        "vendor": r"Vendor:\s*(.+)",
        "invoice_date": r"Invoice Date:\s*(\d{4}-\d{2}-\d{2})",
        "due_date": r"Due Date:\s*(\d{4}-\d{2}-\d{2})",
        "currency": r"Currency:\s*([A-Z]{3})",
        "subtotal": r"Subtotal:\s*([\d,]+\.?\d*)",
        "tax": r"(?<!Sales )Tax:\s*([\d,]+\.?\d*)",
        "discount": r"Discount:\s*([\d,]+\.?\d*)",
        "total": r"(?<!Sub)Total:\s*([\d,]+\.?\d*)",   # excludes "Subtotal:"
    }
    def extract(self, document_text: str) -> tuple[InvoiceExtraction, FieldConfidence]:
        found = {}
        conf = {}
        for field, pattern in self.PATTERNS.items():
            match = re.search(pattern, document_text, re.IGNORECASE)
            if match:
                found[field] = match.group(1).strip()
                conf[field] = 0.95  # exact regex match = high confidence
            else:
                conf[field] = 0.0  # missing = zero confidence, forces review

        if "invoice_number" not in found or "vendor" not in found:
            raise ExtractionError("Mock extractor could not find required fields (invoice_number/vendor)")

        def to_decimal(key: str, default: str = "0") -> Decimal:
            raw = found.get(key, default).replace(",", "")
            try:
                return Decimal(raw)
            except InvalidOperation:
                return Decimal(default)

        extraction = InvoiceExtraction(
            invoice_number=found["invoice_number"],
            vendor=found["vendor"],
            invoice_date=found.get("invoice_date", "2026-01-01"),
            due_date=found.get("due_date"),
            currency=found.get("currency", "NPR"),
            subtotal=to_decimal("subtotal"),
            tax=to_decimal("tax"),
            discount=to_decimal("discount"),
            total=to_decimal("total"),
            line_items=[],  # mock doesn't parse line items — noted as a known limitation
        )

        confidence = FieldConfidence(
            invoice_number=conf["invoice_number"],
            vendor=conf["vendor"],
            invoice_date=conf["invoice_date"],
            subtotal=conf["subtotal"],
            tax=conf["tax"],
            total=conf["total"],
        )
        return extraction, confidence


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def get_extractor(backend: str = "mock") -> BaseExtractor:
    if backend == "live":
        return LiveExtractor()
    if backend == "mock":
        return MockExtractor()
    raise ValueError(f"Unknown backend: {backend}")