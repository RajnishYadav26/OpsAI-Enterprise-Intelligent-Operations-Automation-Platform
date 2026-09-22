"""
src/reports.py

Generates processing reports (daily/weekly/monthly/custom range) from
pipeline_log.jsonl -- the same log every process_document() call writes
to. No re-processing of documents, just aggregation over what already
happened, matching spec section 14's format:

  Documents processed: 2,400
  Automatically processed: 2,170
  Human review: 230
  Automation rate: 90.4%
  Detected anomalies: 41
"""

from __future__ import annotations
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOG_PATH = BASE_DIR / "logs" / "pipeline_log.jsonl"

# An anomaly is counted as "detected" once its score crosses this bar --
# matches the escalation threshold in pipeline.py so the report and the
# routing behavior always agree on what counts as anomalous.
ANOMALY_REPORT_THRESHOLD = 0.70


@dataclass
class ReportPeriod:
    label: str
    start: datetime
    end: datetime


@dataclass
class ProcessingReport:
    period: ReportPeriod
    total_documents: int
    auto_processed: int
    human_review: int
    rejected: int
    detected_anomalies: int
    anomaly_escalations: int
    vendor_breakdown: dict[str, int] = field(default_factory=dict)
    top_issues: dict[str, int] = field(default_factory=dict)

    @property
    def automation_rate(self) -> float:
        return self.auto_processed / self.total_documents if self.total_documents else 0.0

    def render(self) -> str:
        lines = [
            f"=== Processing Report: {self.period.label} ===",
            f"Period: {self.period.start.date()} to {self.period.end.date()}",
            "",
            f"Documents processed:    {self.total_documents:,}",
            f"Automatically processed: {self.auto_processed:,}",
            f"Human review:            {self.human_review:,}",
            f"Rejected:                {self.rejected:,}",
            f"Automation rate:         {self.automation_rate:.1%}",
            "",
            f"Detected anomalies (score >= {ANOMALY_REPORT_THRESHOLD}): {self.detected_anomalies}",
            f"Anomaly-driven escalations to human review:            {self.anomaly_escalations}",
        ]
        if self.vendor_breakdown:
            lines.append("")
            lines.append("Top vendors by volume:")
            for vendor, count in sorted(self.vendor_breakdown.items(), key=lambda x: -x[1])[:5]:
                lines.append(f"  {vendor}: {count}")
        if self.top_issues:
            lines.append("")
            lines.append("Most common validation issue fields:")
            for field_name, count in sorted(self.top_issues.items(), key=lambda x: -x[1])[:5]:
                lines.append(f"  {field_name}: {count}")
        return "\n".join(lines)


def _load_log_entries(log_path: Path = LOG_PATH) -> list[dict]:
    if not log_path.exists():
        return []
    entries = []
    with open(log_path) as f:
        for line in f:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    return entries


def _parse_timestamp(raw: str) -> datetime:
    # Log timestamps are written as isoformat + "Z"
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def generate_report(
    start: datetime,
    end: datetime,
    label: str,
    log_path: Path = LOG_PATH,
) -> ProcessingReport:
    entries = _load_log_entries(log_path)
    in_range = [e for e in entries if start <= _parse_timestamp(e["timestamp"]) < end]

    auto = sum(1 for e in in_range if e["routing"] == "auto_process")
    review = sum(1 for e in in_range if e["routing"] == "human_review")
    rejected = sum(1 for e in in_range if e["routing"] == "rejected")

    detected_anomalies = sum(
        1 for e in in_range
        if e.get("anomaly_score") is not None and e["anomaly_score"] >= ANOMALY_REPORT_THRESHOLD
    )
    anomaly_escalations = sum(
        1 for e in in_range
        if "Escalated from auto-process" in (e.get("routing_reason") or "")
    )

    vendor_breakdown: dict[str, int] = {}
    for e in in_range:
        vendor_breakdown[e["vendor"]] = vendor_breakdown.get(e["vendor"], 0) + 1

    top_issues: dict[str, int] = {}
    for e in in_range:
        for issue in e.get("issues", []):
            top_issues[issue["field"]] = top_issues.get(issue["field"], 0) + 1

    return ProcessingReport(
        period=ReportPeriod(label=label, start=start, end=end),
        total_documents=len(in_range),
        auto_processed=auto,
        human_review=review,
        rejected=rejected,
        detected_anomalies=detected_anomalies,
        anomaly_escalations=anomaly_escalations,
        vendor_breakdown=vendor_breakdown,
        top_issues=top_issues,
    )


def daily_report(day: datetime | None = None) -> ProcessingReport:
    day = (day or datetime.now(timezone.utc)).replace(hour=0, minute=0, second=0, microsecond=0)
    return generate_report(day, day + timedelta(days=1), label=f"Daily — {day.date()}")


def weekly_report(reference: datetime | None = None) -> ProcessingReport:
    reference = reference or datetime.now(timezone.utc)
    start = (reference - timedelta(days=reference.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return generate_report(start, start + timedelta(days=7), label=f"Weekly — week of {start.date()}")


def monthly_report(reference: datetime | None = None) -> ProcessingReport:
    reference = reference or datetime.now(timezone.utc)
    start = reference.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return generate_report(start, end, label=f"Monthly — {start.strftime('%B %Y')}")


def all_time_report() -> ProcessingReport:
    entries = _load_log_entries()
    if not entries:
        now = datetime.now(timezone.utc)
        return generate_report(now, now, label="All-time (no data yet)")
    timestamps = [_parse_timestamp(e["timestamp"]) for e in entries]
    return generate_report(min(timestamps), max(timestamps) + timedelta(seconds=1), label="All-time")