"""Cockpit endpoints: learning visibility, auto-config, trading run-symbol."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_learning_status_shape(client: TestClient) -> None:
    r = client.get("/api/learning/status")
    assert r.status_code == 200
    d = r.json()
    assert "lastTradeProcessed" in d
    assert "pwinUpdated" in d
    assert isinstance(d["pwinUpdated"], bool)


def test_pwin_model_get(client: TestClient) -> None:
    r = client.get("/api/learning/pwin-model?mode=SIM")
    assert r.status_code == 200
    d = r.json()
    assert "accuracy" in d and "brier" in d
    assert "sampleCount" in d


def test_memory_get(client: TestClient) -> None:
    r = client.get("/api/learning/memory?mode=SIM")
    assert r.status_code == 200
    d = r.json()
    assert "buckets" in d and isinstance(d["buckets"], list)


def test_regime_prediction_get(client: TestClient) -> None:
    r = client.get("/api/learning/regime-prediction")
    assert r.status_code == 200
    d = r.json()
    assert "current" in d and "probabilities" in d


def test_auto_config_get(client: TestClient) -> None:
    r = client.get("/api/config/auto-config")
    assert r.status_code == 200
    d = r.json()
    assert "enabled" in d and "changes" in d


def test_pwin_threshold_gates_decision() -> None:
    from core.external_decision import safe_external_decision

    low = safe_external_decision(
        {
            "symbol": "BTC-USD",
            "price": 50000.0,
            "indicators": {"rsi": 50.0, "macd": 0.0, "macdSignal": 0.0},
            "config": {"pwinThreshold": 0.99},
        }
    )
    assert low["signal"] == "WAIT"
