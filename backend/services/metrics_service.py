from datetime import datetime

from backend.db.queries import load_equity, load_trades
from core.currency_display import sim_portfolio_for_display
from core.persistence import load_sim_audit_trades, load_sim_state, load_sim_trades
from core.utils.rounding import round2


def _rows_to_trade_markers(rows: list[dict]) -> list[dict]:
    markers: list[dict] = []
    for row in rows:
        ts_raw = row.get("timestamp")
        entry = float(row.get("entry", 0.0) or 0.0)
        if not ts_raw or entry <= 0:
            continue
        try:
            ts = int(datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00")).timestamp())
        except ValueError:
            continue
        side_raw = str(row.get("side", "")).lower()
        side = "buy" if side_raw in {"long", "buy"} else "sell"
        markers.append(
            {
                "timestamp": ts,
                "price": round2(entry),
                "side": side,
                "pnl": round2(float(row.get("pnl", 0.0) or 0.0)),
            }
        )
    return markers


def get_portfolio_data():
    trades = load_trades()
    equity = load_equity()
    pnl = round2(float(sum(float(t.get("pnl", 0.0)) for t in trades)))
    state = load_sim_state()
    rc = state.get("runtime_config") if isinstance(state.get("runtime_config"), dict) else {}
    raw = {
        "equity": [round2(float(x)) for x in equity],
        "trades": trades,
        "pnl": pnl,
        "realized_pnl": pnl,
        "unrealized_pnl": 0.0,
        "open_positions": [],
        "closed_trade_count": len(trades),
        "open_position_count": 0,
        "cash": 0.0,
        "invested": 0.0,
        "gain_pot": 0.0,
        "audit_trades": [],
    }
    return sim_portfolio_for_display(raw, rc)


def get_live_trade_markers() -> list[dict]:
    """Exchange / `trades` table — Home dashboard markers."""
    return _rows_to_trade_markers(load_trades())


def get_sim_trade_markers() -> list[dict]:
    """Paper sim_trades — Simulation dashboard markers (if used by API)."""
    return _rows_to_trade_markers(load_sim_trades(limit=2000))


def get_trade_markers() -> list[dict]:
    """Deprecated name — same as live markers for GET /trades (Home)."""
    return get_live_trade_markers()


def get_sim_portfolio_data() -> dict:
    state = load_sim_state()
    trades = load_sim_trades(limit=2000)
    audit_trades = load_sim_audit_trades(limit=500)
    starting_capital = round2(float(state.get("starting_capital", 0.0) or 0.0))
    realized_pnl = float(sum(float(t.get("pnl", 0.0) or 0.0) for t in trades))
    rc = state.get("runtime_config") or {}
    open_positions = rc.get("sim_open_positions_snapshot") or []
    if not isinstance(open_positions, list):
        open_positions = []
    unrealized_pnl = float(sum(float(p.get("unrealized_pnl", 0.0) or 0.0) for p in open_positions))
    realized_pnl = round2(realized_pnl)
    unrealized_pnl = round2(unrealized_pnl)
    total_pnl = round2(realized_pnl + unrealized_pnl)
    equity_f = round2(float(state.get("equity", 0.0) or 0.0))
    gain_pot_f = round2(float(state.get("gain_pot", 0.0) or 0.0))
    exposure = round2(float(state.get("current_exposure", 0.0) or 0.0))
    cash = round2(max(0.0, equity_f - exposure))
    invested = exposure
    raw = {
        "equity": [round2(starting_capital + total_pnl)],
        "trades": trades,
        "pnl": total_pnl,
        "realized_pnl": realized_pnl,
        "unrealized_pnl": unrealized_pnl,
        "open_positions": open_positions,
        "closed_trade_count": len(trades),
        "open_position_count": len(open_positions),
        "cash": cash,
        "invested": invested,
        "gain_pot": gain_pot_f,
        "audit_trades": audit_trades,
    }
    rc = rc if isinstance(rc, dict) else {}
    return sim_portfolio_for_display(raw, rc)


def scenario_heatmap() -> dict[str, dict[str, float]]:
    rows = load_trades()
    matrix: dict[str, dict[str, list[float]]] = {}
    for row in rows:
        symbol = str(row.get("symbol") or "UNKNOWN")
        scenario = str(row.get("scenario") or "UNKNOWN")
        pnl = float(row.get("pnl", 0.0) or 0.0)
        matrix.setdefault(symbol, {}).setdefault(scenario, []).append(pnl)
    return {
        symbol: {scenario: float(sum(values) / len(values)) for scenario, values in scenarios.items()}
        for symbol, scenarios in matrix.items()
    }
