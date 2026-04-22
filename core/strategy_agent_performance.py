"""
Per-strategy-agent performance for multi-agent selection (win rate, PnL, drawdown proxy).
"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timezone
from typing import Any

from core.agent_learning import normalize_learning_mode
from core.persistence import get_conn, init_db

AGENT_IDS = (
    "momentum_agent",
    "mean_reversion_agent",
    "breakout_agent",
    "trend_agent",
)


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def _tanh_norm(x: float, scale: float = 50.0) -> float:
    s = max(float(scale), 1e-9)
    return float(max(-1.0, min(1.0, math.tanh(float(x) / s))) * 0.5 + 0.5)


def load_agent_stats(mode: str | None, agent_id: str) -> dict[str, Any]:
    m = normalize_learning_mode(mode)
    aid = str(agent_id or "").strip()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT trades, wins, pnl_sum, max_dd_proxy FROM strategy_agent_stats
            WHERE mode = ? AND agent_id = ?
            """,
            (m, aid),
        ).fetchone()
    except sqlite3.OperationalError:
        conn.close()
        init_db()
        conn = get_conn()
        row = conn.execute(
            """
            SELECT trades, wins, pnl_sum, max_dd_proxy FROM strategy_agent_stats
            WHERE mode = ? AND agent_id = ?
            """,
            (m, aid),
        ).fetchone()
    conn.close()
    if not row:
        return {"trades": 0, "wins": 0, "pnl_sum": 0.0, "max_dd_proxy": 0.0}
    return {
        "trades": int(row[0] or 0),
        "wins": int(row[1] or 0),
        "pnl_sum": float(row[2] or 0.0),
        "max_dd_proxy": float(row[3] or 0.0),
    }


def recent_performance_score(mode: str | None, agent_id: str) -> float:
    """
    Scalar in [0,1] for multi-agent composite (win rate + PnL + drawdown resilience).
    Cold start → 0.5 neutral.
    """
    st = load_agent_stats(mode, agent_id)
    n = int(st["trades"])
    if n <= 0:
        return 0.5
    win_rate = float(st["wins"]) / max(1, n)
    avg_pnl = float(st["pnl_sum"]) / max(1, n)
    pnl_01 = _tanh_norm(avg_pnl, scale=25.0)
    dd = max(0.0, float(st["max_dd_proxy"]))
    dd_term = _clamp01(1.0 - min(1.0, dd / 100.0))
    return _clamp01(0.45 * win_rate + 0.35 * pnl_01 + 0.20 * dd_term)


def record_agent_trade_outcome(
    mode: str | None,
    agent_id: str,
    *,
    pnl: float,
    won: bool,
    dd_proxy: float | None = None,
) -> None:
    """Update aggregates after a closed trade attributed to an agent."""
    m = normalize_learning_mode(mode)
    aid = str(agent_id or "").strip()
    if aid not in AGENT_IDS:
        return
    w = 1 if won else 0
    pnl_f = float(pnl)
    dd = max(0.0, float(dd_proxy or 0.0))
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    c = conn.cursor()
    try:
        c.execute(
            """
            INSERT INTO strategy_agent_stats (mode, agent_id, trades, wins, pnl_sum, max_dd_proxy, last_updated)
            VALUES (?,?,1,?,?,?,?)
            ON CONFLICT(mode, agent_id) DO UPDATE SET
                trades = strategy_agent_stats.trades + 1,
                wins = strategy_agent_stats.wins + excluded.wins,
                pnl_sum = strategy_agent_stats.pnl_sum + excluded.pnl_sum,
                max_dd_proxy = max(strategy_agent_stats.max_dd_proxy, excluded.max_dd_proxy),
                last_updated = excluded.last_updated
            """,
            (m, aid, w, pnl_f, dd, now),
        )
        conn.commit()
    except sqlite3.OperationalError:
        conn.close()
        init_db()
        conn = get_conn()
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO strategy_agent_stats (mode, agent_id, trades, wins, pnl_sum, max_dd_proxy, last_updated)
            VALUES (?,?,1,?,?,?,?)
            ON CONFLICT(mode, agent_id) DO UPDATE SET
                trades = strategy_agent_stats.trades + 1,
                wins = strategy_agent_stats.wins + excluded.wins,
                pnl_sum = strategy_agent_stats.pnl_sum + excluded.pnl_sum,
                max_dd_proxy = max(strategy_agent_stats.max_dd_proxy, excluded.max_dd_proxy),
                last_updated = excluded.last_updated
            """,
            (m, aid, w, pnl_f, dd, now),
        )
        conn.commit()
    conn.close()


def selected_agent_from_trade(trade: dict[str, Any]) -> str | None:
    v = trade.get("selected_strategy_agent") or trade.get("selectedStrategyAgent")
    if v:
        s = str(v).strip()
        return s if s in AGENT_IDS else None
    fj = trade.get("features_json")
    if isinstance(fj, dict):
        parsed = fj
    elif isinstance(fj, str):
        try:
            import json

            o = json.loads(fj)
            parsed = o if isinstance(o, dict) else {}
        except json.JSONDecodeError:
            parsed = {}
    else:
        parsed = {}
    for k in ("selected_strategy_agent", "selectedStrategyAgent"):
        if k in parsed and parsed[k]:
            s = str(parsed[k]).strip()
            if s in AGENT_IDS:
                return s
    return None


def record_agent_outcome_from_closed_trade(trade: dict[str, Any], mode: str | None) -> None:
    aid = selected_agent_from_trade(trade)
    if not aid:
        return
    pnl = float(trade.get("pnl", 0.0) or 0.0)
    won = pnl > 0.0
    dd = None
    try:
        mae = trade.get("mae_pct")
        cn = 0.0
        if isinstance(trade.get("features_json"), str):
            import json

            o = json.loads(trade["features_json"])
            if isinstance(o, dict) and o.get("closed_notional_usd"):
                cn = float(o["closed_notional_usd"])
        if mae is not None and cn > 0:
            dd = abs(float(mae)) * cn
    except (TypeError, ValueError):
        dd = None
    record_agent_trade_outcome(mode, aid, pnl=pnl, won=won, dd_proxy=dd)
