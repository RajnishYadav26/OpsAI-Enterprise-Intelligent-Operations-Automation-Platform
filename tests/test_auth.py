"""
tests/test_auth.py

Tests app.py's API-key authentication using FastAPI's TestClient
(no real server needs to be running). Requires OPSAI_API_KEY to be
set in the test environment BEFORE app.py is imported, since app.py
raises RuntimeError at import time if it's missing.
"""

import os
import pytest

os.environ.setdefault("OPSAI_API_KEY", "test-key-for-pytest-only")

from fastapi.testclient import TestClient
from app import app, API_KEY

client = TestClient(app)


def test_health_check_requires_no_auth():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_reviews_endpoint_rejects_missing_api_key():
    response = client.get("/reviews")
    assert response.status_code == 401


def test_reviews_endpoint_rejects_wrong_api_key():
    response = client.get("/reviews", headers={"X-API-Key": "definitely-wrong-key"})
    assert response.status_code == 401


def test_reviews_endpoint_accepts_correct_api_key():
    response = client.get("/reviews", headers={"X-API-Key": API_KEY})
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_approve_endpoint_rejects_missing_api_key():
    response = client.post("/reviews/some-fake-id/approve", json={"reviewer": "test"})
    assert response.status_code == 401


def test_approve_endpoint_with_valid_key_but_nonexistent_document_returns_404():
    response = client.post(
        "/reviews/some-fake-id-that-does-not-exist/approve",
        json={"reviewer": "test"},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 404


def test_reports_summary_requires_valid_key():
    unauth = client.get("/reports/summary")
    assert unauth.status_code == 401

    auth = client.get("/reports/summary", headers={"X-API-Key": API_KEY})
    assert auth.status_code == 200
    assert "automation_rate" in auth.json()