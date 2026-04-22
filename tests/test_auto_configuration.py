from __future__ import annotations

from unittest.mock import patch

from core.auto_configuration import (
    counterfactual_return_frac,
    expectancy_from_returns,
    maybe_run_auto_configuration,
    normalize_regime_bucket,
    on_trade_closed_bump_auto_config_counter,
    sync_agent_auto_config_to_runtime_keys,
)


def test_normalize_regime():
    assert normalize_regime_bucket("HIGH_VOL") == "VOLATILE"
    assert normalize_regime_bucket("TREND") == "TREND"
    assert normalize_regime_bucket("RANGE") == "RANGE"


def test_counterfactual_long_tp():
    t = {
        "side": "long",
        "entry": 100.0,
        "exit": 102.0,
        "mfe_pct": 0.03,
        "mae_pct": 0.005,
    }
    assert abs(counterfactual_return_frac(t, 0.02, 0.01) - 0.02) < 1e-9


def test_sync_applies_table_row():
    rc = {
        "take_profit_pct": 0.01,
        "stop_loss_pct": 0.02,
        "agent_config_table": {
            "TREND": {
                "takeProfitPct": 0.04,
                "stopLossPct": 0.03,
                "minConfidenceThreshold": 0.72,
                "maxPositionSize": 0.2,
                "tradeCooldown": 200.0,
                "assetSelectionSensitivity": 1.1,
                "meta": {"source": "auto-config", "confidence": 0.9},
            }
        },
    }
    out = sync_agent_auto_config_to_runtime_keys(rc, "TREND")
    assert abs(float(out["take_profit_pct"]) - 0.04) < 1e-6
    assert out["cooldown"] == 200


def test_bump_counter():
    rc = on_trade_closed_bump_auto_config_counter({"auto_config_enabled": True, "auto_config_pending_trades": 0})
    assert rc["auto_config_pending_trades"] == 1
    rc2 = on_trade_closed_bump_auto_config_counter({"auto_config_enabled": False})
    assert rc2.get("auto_config_pending_trades", 0) == 0


def _synthetic_trades(n: int, regime: str):
    rows = []
    for i in range(n):
        win = i % 3 != 0
        rows.append(
            {
                "timestamp": f"t{i}",
                "symbol": "BTC-USD",
                "side": "long",
                "entry": 100.0,
                "exit": 101.0 if win else 99.0,
                "pnl": 1.0 if win else -1.0,
                "mfe_pct": 0.02 if win else 0.005,
                "mae_pct": 0.004 if win else 0.02,
                "market_regime": regime,
            }
        )
    return rows


@patch("core.auto_configuration.load_sim_trades")
def test_maybe_run_updates_table(mock_load):
    mock_load.return_value = _synthetic_trades(120, "TREND")
    rc = {
        "auto_config_enabled": True,
        "auto_config_pending_trades": 50,
        "auto_config_min_trades_per_regime": 20,
        "auto_config_t_stat_min": 0.0,
        "auto_config_walk_forward_frac": 0.2,
        "take_profit_pct": 0.015,
        "stop_loss_pct": 0.02,
        "confidence_threshold": 0.7,
        "sizing_max_base_trade_pct": 0.25,
        "cooldown": 150,
        "asset_selection_sensitivity": 1.0,
    }
    out = maybe_run_auto_configuration(rc, equity=10000.0, drawdown=0.05, max_vol=0.02)
    assert "agent_config_table" in out
    assert "TREND" in out["agent_config_table"]
    assert out["agent_config_table"]["TREND"].get("meta", {}).get("source") == "auto-config"
    assert out["auto_config_pending_trades"] == 0


@patch("core.auto_configuration.load_sim_trades")
def test_expectancy_nonzero(mock_load):
    mock_load.return_value = _synthetic_trades(120, "TREND")
    xs = [
        counterfactual_return_frac(t, 0.02, 0.02)
        for t in reversed(mock_load.return_value[:30])
    ]
    assert isinstance(expectancy_from_returns(xs), float)
