"""
Lightweight tabular Q-learning for exit actions (HOLD / EXIT / PARTIAL_EXIT).

Runs only when `rl_exit_enabled` — still gated in sim_runner *after* stop / trailing / TP.

State is discretized to keep the Q table finite; table persisted in runtime_config["rl_exit_q"].
"""

from __future__ import annotations

import math
import random
from typing import Any, Literal

RL_ACTIONS: tuple[str, ...] = ("HOLD", "EXIT", "PARTIAL_EXIT")
ActionName = Literal["HOLD", "EXIT", "PARTIAL_EXIT"]


def _bucket(x: float, lo: float, hi: float, n: int) -> int:
    if hi <= lo:
        return 0
    t = (float(x) - lo) / (hi - lo)
    t = max(0.0, min(1.0, t))
    return min(n - 1, int(t * n))


def rl_state_key(
    *,
    unrealized_ret: float,
    momentum_1: float,
    momentum_5: float,
    trend: float,
    volatility: float,
    drawdown_frac: float,
    holding_norm: float,
) -> str:
    """Coarse 5-bin discretization per dimension → stable string key."""
    ur = _bucket(unrealized_ret, -0.15, 0.15, 5)
    m1 = _bucket(momentum_1, -1.0, 1.0, 5)
    m5 = _bucket(momentum_5, -1.0, 1.0, 5)
    tr = _bucket(trend, -1.0, 1.0, 5)
    vo = _bucket(volatility, -1.0, 1.0, 5)
    dd = _bucket(drawdown_frac, 0.0, 0.5, 5)
    hn = _bucket(holding_norm, 0.0, 1.0, 5)
    return f"{ur}|{m1}|{m5}|{tr}|{vo}|{dd}|{hn}"


def _get_table(rc: dict[str, Any]) -> dict[str, dict[str, float]]:
    raw = rc.get("rl_exit_q")
    if not isinstance(raw, dict):
        return {}
    t = raw.get("table")
    if not isinstance(t, dict):
        return {}
    out: dict[str, dict[str, float]] = {}
    for sk, row in t.items():
        if not isinstance(row, dict):
            continue
        inner: dict[str, float] = {}
        for a in RL_ACTIONS:
            if a in row:
                try:
                    inner[a] = float(row[a])
                except (TypeError, ValueError):
                    inner[a] = 0.0
        out[str(sk)] = inner
    return out


def _set_table(rc: dict[str, Any], table: dict[str, dict[str, float]]) -> dict[str, Any]:
    out = dict(rc)
    prev = out.get("rl_exit_q")
    meta: dict[str, Any] = {"table": table}
    if isinstance(prev, dict):
        for k in ("epsilon", "alpha", "gamma"):
            if k in prev:
                meta[k] = prev[k]
    out["rl_exit_q"] = meta
    return out


def _prune_table(table: dict[str, dict[str, float]], max_entries: int) -> dict[str, dict[str, float]]:
    if len(table) <= max_entries:
        return table
    # Drop arbitrary oldest half of keys (stable enough for a toy learner)
    keys = list(table.keys())
    drop = keys[: max(0, len(keys) - max_entries // 2)]
    for k in drop:
        table.pop(k, None)
    return table


def get_q(rc: dict[str, Any], state_key: str, action: str) -> float:
    tab = _get_table(rc)
    row = tab.get(state_key) or {}
    return float(row.get(action, 0.0))


def best_action(rc: dict[str, Any], state_key: str) -> ActionName:
    tab = _get_table(rc)
    row = tab.get(state_key) or {}
    best_a: ActionName = "HOLD"
    best_v = float("-inf")
    for a in RL_ACTIONS:
        v = float(row.get(a, 0.0))
        if v > best_v:
            best_v = v
            best_a = a  # type: ignore[assignment]
    return best_a


def choose_rl_action(
    rc: dict[str, Any],
    state_key: str,
    *,
    epsilon: float,
) -> ActionName:
    if random.random() < float(epsilon):
        return random.choice(list(RL_ACTIONS))
    return best_action(rc, state_key)


def update_q_terminal(
    rc: dict[str, Any],
    state_key: str,
    action: ActionName,
    reward_norm: float,
    *,
    alpha: float,
    gamma: float,
    max_entries: int,
) -> dict[str, Any]:
    """
    One-step Q-update with terminal next state (max Q' = 0).
    `reward_norm` should lie in roughly [-1, 1] e.g. tanh-shaped reward.
    """
    tab = _get_table(rc)
    row = dict(tab.get(state_key) or {})
    for a in RL_ACTIONS:
        row.setdefault(a, 0.0)
    cur = float(row.get(action, 0.0))
    r = float(reward_norm)
    target = r  # + gamma * max Q(next) = 0
    new_q = cur + float(alpha) * (target - cur)
    if not math.isfinite(new_q):
        new_q = 0.0
    row[action] = max(-50.0, min(50.0, new_q))
    tab[state_key] = row
    tab = _prune_table(tab, max_entries)
    return _set_table(rc, tab)


def build_rl_state_key_from_position(
    pos: dict[str, Any],
    ml_feats: list[float],
    *,
    rem_usd: float,
    entry: float,
) -> str:
    """
    Align with user state vector: ur, mom1, mom5, trend, vol, drawdown, hold.
    `ml_feats` is the 9-dim exit feature vector from build_exit_feature_vector
    (momenta already scaled to ~[-1, 1]).
    """
    if len(ml_feats) < 9 or float(entry) <= 0:
        return "0|0|0|0|0|0|0"
    ur = float(ml_feats[0])
    m1 = float(ml_feats[1])
    m5 = float(ml_feats[2])
    trend = float(ml_feats[3])
    vol = float(ml_feats[4])
    min_ur = float(pos.get("min_unrealized_pnl_usd", 0.0))
    rem = max(float(rem_usd), 1e-9)
    # Scale-free adverse excursion vs notional
    dd_frac = max(0.0, -min_ur) / rem
    hold_n = float(ml_feats[7])
    return rl_state_key(
        unrealized_ret=ur,
        momentum_1=m1,
        momentum_5=m5,
        trend=trend,
        volatility=vol,
        drawdown_frac=min(0.5, dd_frac),
        holding_norm=hold_n,
    )
