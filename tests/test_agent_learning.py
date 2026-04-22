from __future__ import annotations

import json

import pytest

from core.persistence import init_db


@pytest.fixture
def isolated_db(monkeypatch, tmp_path):
    p = tmp_path / "mia_test.db"
    monkeypatch.setattr("core.persistence.DB_PATH", p)
    init_db()
    yield p


def _trade(**kwargs):
    base = {
        "symbol": "BTC-USD",
        "strategy": "TREND",
        "scenario": "TREND",
        "market_regime": "TREND",
        "pnl": 1.0,
        "mfe_pct": 0.02,
        "mae_pct": 0.01,
        "execution_mode": "SIM",
        "features_json": json.dumps({"entry_quality_score": 0.7, "drawdown_at_entry": 0.05}),
    }
    base.update(kwargs)
    return base


def test_pwin_summary_empty(isolated_db):
    from core.agent_learning import get_pwin_model_summary

    s = get_pwin_model_summary("SIM")
    assert s["sampleCount"] == 0
    assert s["status"] == "degraded"
    assert s["lastTrainedAt"] is None


def test_memory_and_pwin_after_ingest(isolated_db):
    from core.agent_learning import (
        get_memory_by_mode,
        get_pwin_model_summary,
        run_agent_learning_closed_trade,
    )

    rc = {}
    for i in range(35):
        t = _trade(pnl=1.0 if i % 2 == 0 else -1.0)
        rc = run_agent_learning_closed_trade(t, mode="SIM", full_close=True, runtime_config=rc)

    mem = get_memory_by_mode("SIM")
    assert mem["totalTrades"] >= 35
    assert mem["populatedBuckets"] >= 1

    s = get_pwin_model_summary("SIM")
    assert s["sampleCount"] >= 30
    assert s["status"] == "online"
    assert s["lastTrainedAt"] is not None


def test_threshold_optimizer_touch(isolated_db):
    from core.agent_learning import get_threshold_optimizer_status, run_agent_learning_closed_trade

    rc = run_agent_learning_closed_trade(
        _trade(),
        mode="SIM",
        full_close=False,
        runtime_config={},
    )
    st = get_threshold_optimizer_status(rc)
    assert "SIM" in st["lastRunByMode"]
    assert st["intervalMs"] > 0
