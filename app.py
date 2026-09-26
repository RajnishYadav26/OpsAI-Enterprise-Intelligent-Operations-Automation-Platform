"""
app.py

FastAPI backend for the Human Review Dashboard (spec section 8), now
with basic API-key authentication.

SCOPE NOTE: this is a single shared API key, not full RBAC/JWT/OAuth.
That's a deliberate, honest simplification for a single-reviewer demo
system, not a claim of enterprise-grade auth. The spec's ambition
(role-based access control, JWT sessions) would need real user
accounts and a proper auth service -- out of scope here, but the
principle (nothing mutates without a verified credential) is real.

Endpoints:
  GET  /reviews                  - list pending review items
  GET  /reviews/{document_id}    - get one review item
  POST /reviews/{document_id}/approve
  POST /reviews/{document_id}/edit
  POST /reviews/{document_id}/reject
  GET  /reports/summary          - all-time report, for dashboard header stats
  GET  /decisions                - full audit trail
  GET  /health                   - unauthenticated liveness check

Run: uvicorn app:app --reload --port 8000
Then open http://127.0.0.1:8000/docs for interactive API docs.

Set your API key first:
  export OPSAI_API_KEY=some-secret-value-you-choose
If OPSAI_API_KEY is not set, the app refuses to start -- there is no
insecure default to accidentally ship.
"""

from __future__ import annotations
import os
import secrets
from typing import Optional

from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.review import get_pending_reviews, get_review_by_id, record_decision, get_all_decisions
from src.reports import all_time_report

API_KEY = os.environ.get("OPSAI_API_KEY")
if not API_KEY:
    raise RuntimeError(
        "OPSAI_API_KEY environment variable is not set. "
        "Set it before starting the server, e.g.:\n"
        "  export OPSAI_API_KEY=some-secret-value-you-choose\n"
        "There is no default key -- this is intentional, so an insecure "
        "default can never accidentally ship to a real deployment."
    )

app = FastAPI(title="OpsAI Review Dashboard API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # fine for local dev; lock this to the real frontend origin in production
    allow_methods=["*"],
    allow_headers=["*"],
)


def verify_api_key(x_api_key: Optional[str] = Header(None)) -> None:
    """
    FastAPI dependency: every protected route requires this. Uses
    secrets.compare_digest for a constant-time comparison, so response
    timing can't leak information about how much of the key was correct.
    """
    if x_api_key is None or not secrets.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key header")


class DecisionRequest(BaseModel):
    reviewer: str = "unknown_reviewer"
    note: Optional[str] = None
    edits: Optional[dict] = None


@app.get("/health")
def health():
    """Unauthenticated on purpose -- a liveness check shouldn't require a credential."""
    return {"status": "ok"}


@app.get("/reviews", dependencies=[Depends(verify_api_key)])
def list_reviews():
    items = get_pending_reviews()
    return [item.__dict__ for item in items]


@app.get("/reviews/{document_id}", dependencies=[Depends(verify_api_key)])
def get_review(document_id: str):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    return item.__dict__


@app.post("/reviews/{document_id}/approve", dependencies=[Depends(verify_api_key)])
def approve_review(document_id: str, body: DecisionRequest):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    return record_decision(document_id, "approved", reviewer=body.reviewer, note=body.note)


@app.post("/reviews/{document_id}/edit", dependencies=[Depends(verify_api_key)])
def edit_review(document_id: str, body: DecisionRequest):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    if not body.edits:
        raise HTTPException(status_code=400, detail="edit requires at least one field in 'edits'")
    return record_decision(document_id, "edited", reviewer=body.reviewer, edits=body.edits, note=body.note)


@app.post("/reviews/{document_id}/reject", dependencies=[Depends(verify_api_key)])
def reject_review(document_id: str, body: DecisionRequest):
    item = get_review_by_id(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Review item not found or already decided")
    return record_decision(document_id, "rejected", reviewer=body.reviewer, note=body.note)


@app.get("/reports/summary", dependencies=[Depends(verify_api_key)])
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


@app.get("/decisions", dependencies=[Depends(verify_api_key)])
def list_decisions():
    return get_all_decisions()