"""
Lightweight linear RL / contextual bandit policy over MIA_LEARNING_FEATURE_DIM features.

Safety: policy outputs are blended into scores only; hard risk gates in the decision
layer still apply. Requires minimum samples before non-neutral policy output.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone
from typing import Any

import numpy as np

from core.agent_learning import normalize_learning_mode
from core.learning_features import (
    MIA_LEARNING_FEATURE_DIM,
    build_feature_vector_from_closed_trade,
    normalize_feature_row,
)
from core.persistence import get_conn

logger = logging.getLogger(__name__)

RL_EXPERIENCE_CAP = 2500
MIN_RL_SAMPLES_TRAIN = 40
MIN_RL_SAMPLES_ONLINE = 100
RL_RETRAIN_EVERY_N = 55


def compute_trade_rl_reward(trade: dict[str, Any]) -> float:
    """
    reward ≈ pnl - 0.5 * max_drawdown_proxy (USD pain where available).
    """
    pnl = float(trade.get("pnl", 0.0) or 0.0)
    dd_usd = 0.0
    fj = trade.get("features_json")
    parsed: dict[str, Any] = {}
    if isinstance(fj, dict):
        parsed = fj
    elif isinstance(fj, str):
        try:
            o = json.loads(fj)
            if isinstance(o, dict):
                parsed = o
        except json.JSONDecodeError:
            parsed = {}
    mu = parsed.get("min_unrealized_pnl_usd")
    if mu is not None:
        try:
            dd_usd = max(0.0, -float(mu))
        except (TypeError, ValueError):
            dd_usd = 0.0
    else:
        try:
            mae = abs(float(trade.get("mae_pct") or 0.0))
            cn = float(parsed.get("closed_notional_usd") or 0.0)
            if cn > 0:
                dd_usd = mae * cn
            else:
                ent = float(trade.get("entry") or 0.0)
                if ent > 0:
                    dd_usd = mae * ent * 0.5
        except (TypeError, ValueError):
            dd_usd = 0.0
    return float(pnl - 0.5 * dd_usd)


def _append_rl_row(mode: str, feat: list[float], action: int, reward: float) -> None:
    m = normalize_learning_mode(mode)
    if len(feat) != MIA_LEARNING_FEATURE_DIM:
        return
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO agent_rl_rows (mode, action, reward, features_json, created_at)
        VALUES (?,?,?,?,?)
        """,
        (m, int(action), float(reward), json.dumps(feat), now),
    )
    c.execute("SELECT COUNT(*) FROM agent_rl_rows WHERE mode = ?", (m,))
    cnt = int(c.fetchone()[0])
    excess = cnt - RL_EXPERIENCE_CAP
    if excess > 0:
        c.execute(
            """
            DELETE FROM agent_rl_rows WHERE id IN (
                SELECT id FROM agent_rl_rows WHERE mode = ? ORDER BY id ASC LIMIT ?
            )
            """,
            (m, excess),
        )
    conn.commit()
    conn.close()


def append_rl_transition(mode: str, feat: list[float], action: int, reward: float) -> None:
    """Record one closed-trade transition (action: 0=long/BUY, 1=short/SELL)."""
    try:
        _append_rl_row(mode, feat, action, reward)
    except Exception as exc:
        logger.warning("append_rl_transition failed: %s", exc)


def _load_rl_xy(mode: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    m = normalize_learning_mode(mode)
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT action, reward, features_json FROM agent_rl_rows
        WHERE mode = ? ORDER BY id DESC LIMIT ?
        """,
        (m, RL_EXPERIENCE_CAP),
    ).fetchall()
    conn.close()
    if len(rows) < 2:
        return np.zeros((0, MIA_LEARNING_FEATURE_DIM)), np.zeros((0,)), np.zeros((0,))
    X_list: list[list[float]] = []
    y_list: list[float] = []
    a_list: list[int] = []
    for action, reward, feat_raw in reversed(rows):
        feat = normalize_feature_row(json.loads(feat_raw))
        if feat is None:
            continue
        X_list.append(feat)
        y_list.append(float(reward))
        a_list.append(int(action))
    if not X_list:
        return np.zeros((0, MIA_LEARNING_FEATURE_DIM)), np.zeros((0,)), np.zeros((0,))
    return np.array(X_list, dtype=float), np.array(y_list, dtype=float), np.array(a_list, dtype=int)


def _fit_linear_head(X: np.ndarray, y: np.ndarray) -> np.ndarray | None:
    """Returns weight vector length D+1 with bias first."""
    if X.shape[0] < 5:
        return None
    n, d = X.shape
    X1 = np.concatenate([np.ones((n, 1)), X], axis=1)
    try:
        w, *_ = np.linalg.lstsq(X1, y, rcond=1e-6)
        return w.astype(float)
    except Exception as exc:
        logger.debug("RL lstsq failed: %s", exc)
        return None


def train_and_store_rl_policy(mode: str) -> None:
    m = normalize_learning_mode(mode)
    X, y, a = _load_rl_xy(m)
    n = int(X.shape[0])
    now = datetime.now(timezone.utc).isoformat()
    if n < MIN_RL_SAMPLES_TRAIN:
        return
    heads: dict[str, list[float]] = {}
    for name, mask_val in (("buy", 0), ("sell", 1)):
        mask = a == mask_val
        if int(np.sum(mask)) < 8:
            heads[name] = [0.0] * (MIA_LEARNING_FEATURE_DIM + 1)
            continue
        w = _fit_linear_head(X[mask], y[mask])
        heads[name] = [float(x) for x in w.tolist()] if w is not None else [0.0] * (MIA_LEARNING_FEATURE_DIM + 1)
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO agent_rl_model (mode, weights_json, feature_dim, sample_count, last_trained_at)
        VALUES (?,?,?,?,?)
        ON CONFLICT(mode) DO UPDATE SET
            weights_json = excluded.weights_json,
            feature_dim = excluded.feature_dim,
            sample_count = excluded.sample_count,
            last_trained_at = excluded.last_trained_at
        """,
        (m, json.dumps(heads), MIA_LEARNING_FEATURE_DIM, n, now),
    )
    conn.commit()
    conn.close()


def _rl_row_count(mode: str) -> int:
    m = normalize_learning_mode(mode)
    conn = get_conn()
    row = conn.execute("SELECT COUNT(*) FROM agent_rl_rows WHERE mode = ?", (m,)).fetchone()
    conn.close()
    return int(row[0]) if row else 0


def maybe_train_rl_policy(runtime_config: dict[str, Any], mode: str) -> dict[str, Any]:
    """Periodic RL fit; respects runtime_config rl_policy_enabled."""
    rc = dict(runtime_config or {})
    if not bool(rc.get("rl_policy_enabled", True)):
        return rc
    m = normalize_learning_mode(mode)
    n = _rl_row_count(m)
    if n < MIN_RL_SAMPLES_TRAIN:
        return rc
    every = max(30, int(rc.get("rl_retrain_every_n", RL_RETRAIN_EVERY_N)))
    if n % every != 0:
        return rc
    try:
        train_and_store_rl_policy(m)
    except Exception as exc:
        logger.warning("RL train failed: %s", exc)
    return rc


def load_rl_weights(mode: str | None) -> dict[str, list[float]] | None:
    m = normalize_learning_mode(mode)
    conn = get_conn()
    row = conn.execute(
        "SELECT weights_json, feature_dim FROM agent_rl_model WHERE mode = ?",
        (m,),
    ).fetchone()
    conn.close()
    if not row:
        return None
    dim = int(row[1] or 0)
    if dim != MIA_LEARNING_FEATURE_DIM:
        return None
    try:
        o = json.loads(row[0])
        if not isinstance(o, dict):
            return None
        return o  # type: ignore[return-value]
    except json.JSONDecodeError:
        return None


def _q_value(weights: list[float] | None, feat: list[float]) -> float:
    if not weights or len(weights) != MIA_LEARNING_FEATURE_DIM + 1:
        return 0.0
    x = np.array([1.0] + feat, dtype=float)
    w = np.array(weights, dtype=float)
    return float(np.dot(w, x))


def predict_policy_scores(feat: list[float], mode: str | None) -> dict[str, float]:
    """Raw-ish Q estimates squashed to [0,1] for fusion (never raises)."""
    out = {"BUY": 0.5, "SELL": 0.5, "WAIT": 0.5}
    try:
        if len(feat) != MIA_LEARNING_FEATURE_DIM:
            return out
        if _rl_row_count(normalize_learning_mode(mode)) < MIN_RL_SAMPLES_ONLINE:
            return out
        heads = load_rl_weights(mode)
        if not heads:
            return out
        def _sq(z: float) -> float:
            z = max(-5.0, min(5.0, z))
            return float(1.0 / (1.0 + math.exp(-z)))

        qb = _q_value(heads.get("buy"), feat)
        qs = _q_value(heads.get("sell"), feat)
        out["BUY"] = _sq(qb / 10.0)
        out["SELL"] = _sq(qs / 10.0)
        out["WAIT"] = _sq(-(abs(qb) + abs(qs)) / 20.0 + 0.5)
        return out
    except Exception as exc:
        logger.debug("predict_policy_scores: %s", exc)
        return out


def policy_score_for_signal(feat: list[float], mode: str | None, signal: str) -> float:
    """Scalar in [0,1] aligned with current directional signal for score fusion."""
    s = str(signal or "HOLD").strip().upper()
    if s == "HOLD":
        s = "WAIT"
    scores = predict_policy_scores(feat, mode)
    if s == "BUY":
        return float(scores["BUY"])
    if s == "SELL":
        return float(scores["SELL"])
    return float(scores["WAIT"])


def ingest_closed_trade_for_rl(trade: dict[str, Any], mode: str) -> None:
    """Build entry-causal features and append RL experience (full closes only)."""
    try:
        side = str(trade.get("side") or "").lower()
        if side not in ("long", "short"):
            return
        action = 0 if side == "long" else 1
        x = build_feature_vector_from_closed_trade(trade)
        r = compute_trade_rl_reward(trade)
        append_rl_transition(mode, x, action, r)
    except Exception as exc:
        logger.debug("ingest_closed_trade_for_rl: %s", exc)
