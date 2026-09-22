"""
src/anomaly.py

Isolation Forest anomaly detection over invoice features, with
explainability: a raw model score alone is not useful to a reviewer,
so every score comes with human-readable reasons derived from the
same features the model saw.

Design notes:
  - Trained once on synthetic vendor history (scripts/generate_training_data.py),
    then reused to score new invoices at pipeline time.
  - Isolation Forest's decision_function is negated and min-max normalized
    to a 0-1 "anomaly_score" (1 = most anomalous), matching the spec's
    example format (Anomaly score = 0.94).
  - Explanations are rule-based over the SAME features fed to the model,
    not derived from the model internals (Isolation Forest doesn't expose
    per-feature attribution cleanly) -- this keeps the explanation honest
    about what it is: a secondary interpretation layer, not the model's
    literal reasoning.
"""

from __future__ import annotations
import json
import pickle
from dataclasses import dataclass
from pathlib import Path

from sklearn.ensemble import IsolationForest

from src.schema import InvoiceExtraction
from src.features import compute_features, InvoiceFeatures

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = BASE_DIR / "models" / "isolation_forest.pkl"
TRAINING_DATA_PATH = BASE_DIR / "data" / "vendor_invoice_history.json"


@dataclass
class AnomalyResult:
    anomaly_score: float          # 0.0 (typical) to 1.0 (highly anomalous)
    reasons: list[str]
    features: InvoiceFeatures


def _record_to_invoice(record: dict) -> InvoiceExtraction:
    return InvoiceExtraction(
        invoice_number=record["invoice_number"],
        vendor=record["vendor"],
        invoice_date=record["invoice_date"],
        currency="NPR",
        subtotal=str(record["subtotal"]),
        tax=str(record["tax"]),
        discount=str(record.get("discount", 0)),
        total=str(record["total"]),
    )


def _build_training_features(records: list[dict]) -> tuple[list[list[float]], list[bool]]:
    """
    For each invoice, computes features using only the PRIOR invoices from
    the same vendor (chronologically) -- mirrors how scoring works in
    production, where you never have access to future invoices.
    """
    by_vendor: dict[str, list[dict]] = {}
    for r in records:
        by_vendor.setdefault(r["vendor"], []).append(r)
    for vendor in by_vendor:
        by_vendor[vendor].sort(key=lambda r: r["invoice_date"])

    vectors, labels = [], []
    for vendor, vendor_records in by_vendor.items():
        history: list[InvoiceExtraction] = []
        for record in vendor_records:
            invoice = _record_to_invoice(record)
            features = compute_features(invoice, history)
            vectors.append(features.as_vector())
            labels.append(record.get("is_anomaly", False))
            history.append(invoice)  # this invoice becomes part of history for the NEXT one

    return vectors, labels


class AnomalyModel:
    def __init__(self):
        self.model: IsolationForest | None = None
        self._score_min: float = 0.0
        self._score_max: float = 1.0

    def train(self, training_data_path: Path = TRAINING_DATA_PATH, contamination: float = 0.10) -> dict:
        records = json.loads(training_data_path.read_text())
        vectors, labels = _build_training_features(records)

        self.model = IsolationForest(
            n_estimators=200,
            contamination=contamination,
            random_state=42,
        )
        self.model.fit(vectors)

        # decision_function: higher = more normal. Negate so higher = more anomalous,
        # then record min/max for 0-1 normalization at scoring time.
        raw_scores = [-s for s in self.model.decision_function(vectors)]
        self._score_min = min(raw_scores)
        self._score_max = max(raw_scores)

        # Quick training-set self-evaluation using the labels we deliberately
        # did NOT give the model -- this is diagnostic only, never used to fit.
        predictions = self.model.predict(vectors)  # -1 = anomaly, 1 = normal
        predicted_anomaly = [p == -1 for p in predictions]
        true_positives = sum(1 for pred, true in zip(predicted_anomaly, labels) if pred and true)
        total_actual_anomalies = sum(labels)
        total_predicted_anomalies = sum(predicted_anomaly)
        recall = true_positives / total_actual_anomalies if total_actual_anomalies else 0.0
        precision = true_positives / total_predicted_anomalies if total_predicted_anomalies else 0.0

        return {
            "training_invoices": len(vectors),
            "actual_anomalies": total_actual_anomalies,
            "predicted_anomalies": total_predicted_anomalies,
            "recall": round(recall, 3),
            "precision": round(precision, 3),
        }

    def save(self, path: Path = MODEL_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump({"model": self.model, "score_min": self._score_min, "score_max": self._score_max}, f)

    def load(self, path: Path = MODEL_PATH) -> None:
        with open(path, "rb") as f:
            data = pickle.load(f)
        self.model = data["model"]
        self._score_min = data["score_min"]
        self._score_max = data["score_max"]

    def score(self, invoice: InvoiceExtraction, vendor_history: list[InvoiceExtraction]) -> AnomalyResult:
        if self.model is None:
            raise RuntimeError("Model not trained or loaded. Call train() or load() first.")

        features = compute_features(invoice, vendor_history)
        vector = features.as_vector()

        raw_score = -self.model.decision_function([vector])[0]
        span = (self._score_max - self._score_min) or 1.0
        normalized = (raw_score - self._score_min) / span
        anomaly_score = max(0.0, min(1.0, normalized))  # clip to [0,1] for scores outside training range

        reasons = self._explain(features)

        return AnomalyResult(anomaly_score=round(anomaly_score, 4), reasons=reasons, features=features)

    def _explain(self, features: InvoiceFeatures) -> list[str]:
        reasons = []

        if features.vendor_invoice_count == 0:
            reasons.append("No prior invoice history for this vendor — nothing to compare against yet")
            return reasons

        if abs(features.amount_zscore) >= 3:
            direction = "above" if features.amount_zscore > 0 else "below"
            reasons.append(
                f"Invoice amount is {abs(features.amount_zscore):.1f} standard deviations {direction} "
                f"this vendor's average (₨{features.vendor_average:,.0f})"
            )
        elif abs(features.amount_zscore) >= 2:
            direction = "above" if features.amount_zscore > 0 else "below"
            reasons.append(
                f"Invoice amount is notably {direction} this vendor's typical range "
                f"(z-score {features.amount_zscore:.1f})"
            )

        if features.tax_ratio >= 0.25:
            reasons.append(f"Tax ratio ({features.tax_ratio:.1%}) is unusually high relative to typical rates (~13%)")

        if features.invoice_frequency >= 4.0:
            reasons.append(f"Unusually high invoice frequency from this vendor (~{features.invoice_frequency:.1f} invoices per 30 days)")

        if not reasons:
            reasons.append("No single feature stands out, but the overall pattern differs from this vendor's history")

        return reasons