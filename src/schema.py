"""
src/schema.py

Pydantic models for the OpsAI Document Intelligence pipeline.
Phase 1 scope: Invoice documents only. Other document types
(PO, receipt, contract) can extend InvoiceExtraction's pattern later.
"""

from __future__ import annotations
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class DocumentType(str, Enum):
    INVOICE = "invoice"
    PURCHASE_ORDER = "purchase_order"
    RECEIPT = "receipt"
    CONTRACT = "contract"
    GENERAL = "general_business_document"


class LineItem(BaseModel):
    description: str
    quantity: float = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    line_total: Decimal = Field(ge=0)


class InvoiceExtraction(BaseModel):
    """Raw extraction output before validation is applied."""
    invoice_number: str
    vendor: str
    invoice_date: date
    due_date: Optional[date] = None
    currency: str = Field(min_length=3, max_length=3)
    subtotal: Decimal = Field(ge=0)
    tax: Decimal = Field(ge=0)
    discount: Decimal = Field(default=Decimal("0"), ge=0)
    total: Decimal = Field(ge=0)
    line_items: list[LineItem] = Field(default_factory=list)

    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, v: str) -> str:
        return v.upper()


class FieldConfidence(BaseModel):
    """Per-field confidence score, 0.0-1.0, from the extraction model."""
    invoice_number: float = Field(ge=0, le=1)
    vendor: float = Field(ge=0, le=1)
    invoice_date: float = Field(ge=0, le=1)
    subtotal: float = Field(ge=0, le=1)
    tax: float = Field(ge=0, le=1)
    total: float = Field(ge=0, le=1)

    def overall(self) -> float:
        """Weighted overall confidence. Total/tax matter most for auditors."""
        weights = {
            "invoice_number": 0.15,
            "vendor": 0.15,
            "invoice_date": 0.10,
            "subtotal": 0.15,
            "tax": 0.20,
            "total": 0.25,
        }
        return sum(getattr(self, f) * w for f, w in weights.items())


class ValidationIssue(BaseModel):
    field: str
    severity: str  # "error" | "warning"
    message: str


class ValidationResult(BaseModel):
    passed_schema: bool
    passed_business_rules: bool
    is_duplicate: bool
    issues: list[ValidationIssue] = Field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(i.severity == "error" for i in self.issues)


class RoutingDecision(str, Enum):
    AUTO_PROCESS = "auto_process"
    HUMAN_REVIEW = "human_review"
    REJECTED = "rejected"


class PipelineResult(BaseModel):
    document_id: str
    extraction: InvoiceExtraction
    confidence: FieldConfidence
    validation: ValidationResult
    routing: RoutingDecision
    routing_reason: str