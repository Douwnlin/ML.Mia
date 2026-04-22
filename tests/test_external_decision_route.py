"""HTTP integration: POST /api/external/decision minimal body → full non-null contract."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.main import app

_CONTRACT_KEYS = (
    "signal",
    "confidence",
    "pwin",
    "regime",
    "entryQuality",
    "tradeGrade",
    "positionSize",
    "tp",
    "sl",
    "reasoning",
    "metadata",
    "version",
)


@pytest.fixture
def external_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv("MIA_EXTERNAL_DECISION_TOKEN", raising=False)
    monkeypatch.delenv("EXTERNAL_DECISION_TOKEN", raising=False)
    return TestClient(app)


def test_external_decision_minimal_body_all_keys_non_null(external_client: TestClient) -> None:
    r = external_client.post("/api/external/decision", json={})
    assert r.status_code == 200
    data = r.json()
    for key in _CONTRACT_KEYS:
        assert key in data, f"missing key: {key}"
        assert data[key] is not None, f"null value for key: {key}"
    assert isinstance(data["reasoning"], list)
    assert all(item is not None for item in data["reasoning"])
    assert isinstance(data["metadata"], dict)
    assert "pwin" in data["metadata"]
    assert "pwin" in data and data["pwin"] is not None
    assert "regime" in data and data["regime"] is not None
