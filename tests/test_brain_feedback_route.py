"""POST /api/brain/feedback — closed-loop learning ingest."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from core.learning_features import MIA_LEARNING_FEATURE_DIM


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv("MIA_EXTERNAL_DECISION_TOKEN", raising=False)
    monkeypatch.delenv("EXTERNAL_DECISION_TOKEN", raising=False)
    p = TestClient(app)
    return p


def test_brain_feedback_ok(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr("core.persistence.DB_PATH", tmp_path / "fb.db")
    from core.persistence import init_db

    init_db()
    r = client.post(
        "/api/brain/feedback",
        json={
            "symbol": "BTC-USD",
            "side": "long",
            "entry": 100.0,
            "exit": 101.0,
            "pnl": 5.0,
            "executionMode": "SIM",
            "entryFeatures": {"entry_quality_score": 0.6, "rsi": 55.0},
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data.get("ok") is True
    assert data.get("ingested_pwin") is True
    assert data.get("feature_dim") == MIA_LEARNING_FEATURE_DIM


def test_brain_feedback_requires_symbol(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr("core.persistence.DB_PATH", tmp_path / "fb2.db")
    from core.persistence import init_db

    init_db()
    r = client.post("/api/brain/feedback", json={"side": "long", "pnl": 1.0})
    assert r.status_code == 200
    assert r.json().get("ok") is False
