"""MFE/MAE adaptive TP/SL + expectancy grid."""

from __future__ import annotations

from core.exit_optimization import (
    expectancy_for_tpsl,
    grid_search_expectancy,
    on_trade_closed_update_adaptive_tpsl,
    resolve_adaptive_tpsl_for_entry,
)
from core.position_management import excursion_metrics_at_close, update_price_excursion


def test_excursion_long():
    pos = {"entry": 100.0, "side": "long", "excursion_high": 100.0, "excursion_low": 100.0}
    pos = update_price_excursion(pos, 102.0)
    pos = update_price_excursion(pos, 99.0)
    ex = excursion_metrics_at_close(pos=pos, exit_price=101.0, side="long")
    assert abs(ex["mfe_pct"] - 0.02) < 1e-9
    assert abs(ex["mae_pct"] - 0.01) < 1e-9


def test_expectancy_grid_prefers_sensible_tp_sl():
    trades = []
    for _ in range(30):
        trades.append(
            {
                "entry": 100.0,
                "exit": 101.5,
                "side": "long",
                "mfe_pct": 0.025,
                "mae_pct": 0.004,
                "trade_grade": "A",
                "market_regime": "TREND",
            }
        )
    g = grid_search_expectancy(
        trades, tp_min=0.01, tp_max=0.03, sl_min=0.005, sl_max=0.02, tp_step=0.005, sl_step=0.005
    )
    assert g is not None
    tp, sl, ex = g
    assert tp >= 0.01
    assert sl >= 0.005
    assert ex > 0


def test_resolve_adaptive_disabled():
    tp, sl = resolve_adaptive_tpsl_for_entry({}, trade_grade="A", market_regime="TREND")
    assert tp is None and sl is None


def test_on_trade_closed_every_n():
    rc = {
        "tpsl_adaptive_enabled": True,
        "tpsl_adaptive_every_n_trades": 2,
        "tpsl_adaptive_min_trades": 3,
        "_tpsl_adaptive_close_count": 0,
    }
    tiny = [
        {"entry": 100, "exit": 101, "side": "long", "mfe_pct": 0.02, "mae_pct": 0.01, "trade_grade": "A", "market_regime": "TREND"}
    ]
    rc2 = on_trade_closed_update_adaptive_tpsl(rc, tiny)
    assert rc2["_tpsl_adaptive_close_count"] == 1
    assert "tpsl_adaptive_suggestion" not in rc2 or not rc2.get("tpsl_adaptive_suggestion", {}).get("ok")
    rc3 = on_trade_closed_update_adaptive_tpsl(rc2, tiny * 5)
    assert rc3["_tpsl_adaptive_close_count"] == 2
    assert "tpsl_adaptive_suggestion" in rc3
