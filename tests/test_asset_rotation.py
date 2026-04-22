from __future__ import annotations

from core.asset_rotation import (
    maybe_refresh_asset_rotation,
    refresh_asset_rotation_snapshot,
    rotation_allows_entry,
)


def test_rotation_disabled_allows_all():
    rc = {"asset_rotation_enabled": False}
    rc2, active = maybe_refresh_asset_rotation(
        rc,
        universe_symbols=["BTC-USD", "ETH-USD"],
        volatility_snapshot={"BTC-USD": {"value": 0.02}, "ETH-USD": {"value": 0.03}},
        trend_by_symbol={"BTC-USD": 0.5, "ETH-USD": -0.2},
        trades=[],
        now_ts=1e9,
    )
    assert active is None
    assert rotation_allows_entry("BTC-USD", rc2)


def test_refresh_produces_scores_and_active():
    rc = {
        "asset_rotation_enabled": True,
        "asset_rotation_interval_sec": 60,
        "asset_rotation_max_active": 3,
        "asset_rotation_min_active": 2,
        "asset_rotation_core_slots": 2,
        "asset_rotation_trade_lookback": 50,
    }
    trades = [
        {"symbol": "BTC-USD", "pnl": 10.0},
        {"symbol": "BTC-USD", "pnl": 5.0},
        {"symbol": "ETH-USD", "pnl": -2.0},
        {"symbol": "SOL-USD", "pnl": 1.0},
    ]
    snap = refresh_asset_rotation_snapshot(
        rc,
        universe_symbols=["BTC-USD", "ETH-USD", "SOL-USD"],
        volatility_snapshot={
            "BTC-USD": {"value": 0.02},
            "ETH-USD": {"value": 0.04},
            "SOL-USD": {"value": 0.025},
        },
        trend_by_symbol={"BTC-USD": 0.8, "ETH-USD": 0.1, "SOL-USD": 0.3},
        trades=trades,
        now_ts=1000.0,
        scan_assets_fn=None,
    )
    assert len(snap["active_symbols"]) >= 2
    assert len(snap["ranked"]) == 3
    assert snap["ranked"][0]["symbol"]


def test_rotation_allows_only_active():
    rc = {
        "asset_rotation_enabled": True,
        "asset_rotation": {"active_symbols": ["BTC-USD"], "ok": True},
    }
    assert rotation_allows_entry("BTC-USD", rc) is True
    assert rotation_allows_entry("ETH-USD", rc) is False
