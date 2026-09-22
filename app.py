"""
app.py

FastAPI backend for the Human Review Dashboard (spec section 8).

Endpoints:
  GET  /reviews                  - list pending review items
  GET  /reviews/{document_id}    - get one review item
  POST /reviews/{document_id}/approve
  POST /reviews/{document_id}/edit
  POST /reviews/{document_id}/reject
  GET  /reports/summary          - all-time report, for dashboard header stats

Run: uvicorn app:app --reload --port 8000
Then open http://127.0.0.1:8000/docs for interactive API docs.
"""

from __future__ import annotations
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.review import get_pending_reviews, get_review_by_id, record_decision, get_all_decisions
from src.reports import all_time_report

app = FastAPI(title="OpsAI Review Dashboard API")

# CORS: wide open here because the frontend is a static file opened locally
# during development. This is exactly the kind of thing spec section 15
# flags under "CORS configuration" -- in a real deployment this would be
# locked to the actual frontend origin, not "*".
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class DecisionRequest(BaseModel):
    reviewer: str = "unknown_reviewer"
    note: Optional[str] = None
    edits: Optional[dict] = None  # only used by /edit


@app.get("/reviews")
def list_reviews():
    items = get_pending_reviews()
    return [item.__dict__ for item in items]


@app.get("/reviews/{document_id}")
def get_review(document_id: str):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    return item.__dict__


@app.post("/reviews/{document_id}/approve")
def approve_review(document_id: str, body: DecisionRequest):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    entry = record_decision(document_id, "approved", reviewer=body.reviewer, note=body.note)
    return entry


@app.post("/reviews/{document_id}/edit")
def edit_review(document_id: str, body: DecisionRequest):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    if not body.edits:
        raise HTTPException(status_code=400, detail="edit requires at least one field in 'edits'")
    entry = record_decision(document_id, "edited", reviewer=body.reviewer, edits=body.edits, note=body.note)
    return entry


@app.post("/reviews/{document_id}/reject")
def reject_review(document_id: str, body: DecisionRequest):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    entry = record_decision(document_id, "rejected", reviewer=body.reviewer, note=body.note)
    return entry


@app.get("/reports/summary")
def report_summary():
    report = all_time_report()
    return {
        "total_documents": report.total_documents,
        "auto_processed": report.auto_processed,
        "human_review": report.human_review,
        "rejected": report.rejected,
        "automation_rate": round(report.automation_rate, 4),
        "detected_anomalies": report.detected_anomalies,
    }


@app.get("/decisions")
def list_decisions():
    return get_all_decisions()