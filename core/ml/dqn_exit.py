"""
NumPy DQN-style head for exit actions (HOLD / EXIT / PARTIAL_EXIT).

Persists weights + replay buffer in runtime_config["rl_dqn"]. No TensorFlow/PyTorch dependency.
"""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np

from core.ml.rl_exit_agent import RL_ACTIONS, ActionName

DQN_STATE_DIM = 16
DQN_HIDDEN = 64
N_ACTIONS = 3
ACTION_TO_IDX: dict[str, int] = {"HOLD": 0, "EXIT": 1, "PARTIAL_EXIT": 2}
IDX_TO_ACTION: dict[int, str] = {0: "HOLD", 1: "EXIT", 2: "PARTIAL_EXIT"}


def _relu(x: np.ndarray) -> np.ndarray:
    return np.maximum(0.0, x)


def _relu_grad(x: np.ndarray) -> np.ndarray:
    return (x > 0).astype(np.float64)


def init_dqn_weights(seed: int = 42) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    lim1 = math.sqrt(2.0 / DQN_STATE_DIM)
    lim2 = math.sqrt(2.0 / DQN_HIDDEN)
    return {
        "W1": rng.normal(0.0, lim1, size=(DQN_STATE_DIM, DQN_HIDDEN)).astype(np.float64),
        "b1": np.zeros(DQN_HIDDEN, dtype=np.float64),
        "W2": rng.normal(0.0, lim2, size=(DQN_HIDDEN, DQN_HIDDEN)).astype(np.float64),
        "b2": np.zeros(DQN_HIDDEN, dtype=np.float64),
        "W3": rng.normal(0.0, lim2, size=(DQN_HIDDEN, N_ACTIONS)).astype(np.float64),
        "b3": np.zeros(N_ACTIONS, dtype=np.float64),
    }


def weights_from_runtime(rc: dict[str, Any]) -> dict[str, np.ndarray]:
    raw = rc.get("rl_dqn")
    if not isinstance(raw, dict) or not raw.get("W1"):
        return init_dqn_weights()
    try:
        return {k: np.asarray(raw[k], dtype=np.float64) for k in ("W1", "b1", "W2", "b2", "W3", "b3")}
    except Exception:
        return init_dqn_weights()


def weights_to_runtime(w: dict[str, np.ndarray]) -> dict[str, list[float]]:
    return {k: np.asarray(v, dtype=np.float64).tolist() for k, v in w.items()}


def forward_q(x: np.ndarray, w: dict[str, np.ndarray]) -> tuple[np.ndarray, tuple]:
    """Returns Q(s,·) and cache for backprop."""
    z1 = x @ w["W1"] + w["b1"]
    a1 = _relu(z1)
    z2 = a1 @ w["W2"] + w["b2"]
    a2 = _relu(z2)
    q = a2 @ w["W3"] + w["b3"]
    return q, (x, z1, a1, z2, a2)


def backward_q(
    w: dict[str, np.ndarray],
    cache: tuple,
    action_idx: int,
    target_q: float,
    lr: float,
) -> dict[str, np.ndarray]:
    """One TD step: MSE on Q(s,a) vs target."""
    x, z1, a1, z2, a2 = cache
    q, _ = forward_q(x, w)
    q = q.copy()
    err = float(q[action_idx] - target_q)
    dq = np.zeros(N_ACTIONS, dtype=np.float64)
    dq[action_idx] = err

    dW3 = np.outer(a2, dq)
    db3 = dq
    da2 = w["W3"] @ dq
    dz2 = da2 * _relu_grad(z2)
    dW2 = np.outer(a1, dz2)
    db2 = dz2
    da1 = w["W2"] @ dz2
    dz1 = da1 * _relu_grad(z1)
    dW1 = np.outer(x, dz1)
    db1 = dz1

    out = {k: w[k].copy() for k in w}
    out["W3"] -= float(lr) * dW3
    out["b3"] -= float(lr) * db3
    out["W2"] -= float(lr) * dW2
    out["b2"] -= float(lr) * db2
    out["W1"] -= float(lr) * dW1
    out["b1"] -= float(lr) * db1
    # Clip weights for stability
    for key in out:
        out[key] = np.clip(out[key], -5.0, 5.0)
    return out


def build_dqn_state_vector(
    ml_feats: list[float],
    pos: dict[str, Any],
    *,
    trend_15m: float,
    regime: str,
    portfolio_equity: float,
    portfolio_drawdown: float,
    exposure_usd: float,
    portfolio_vol: float,
) -> list[float]:
    """Continuous state (~16-D): position + market + regime one-hot + portfolio context."""
    f = ml_feats + [0.0] * 9
    ur = float(f[0])
    m1 = float(f[1])
    m5 = float(f[2])
    trend_e = float(f[3])
    vol = float(f[4])
    hold = float(f[7])
    align = float(f[8])
    rem = max(float(pos.get("remaining_size_usd", pos.get("size_usd", 1.0)) or 1.0), 1e-9)
    min_ur = float(pos.get("min_unrealized_pnl_usd", 0.0))
    dd_frac = max(0.0, -min_ur) / rem
    t15 = max(-1.0, min(1.0, float(trend_15m) * 5.0))
    eq = max(float(portfolio_equity), 1e-9)
    r1 = 1.0 if regime == "TREND" else 0.0
    r2 = 1.0 if regime == "RANGE" else 0.0
    r3 = 1.0 if regime == "HIGH_VOL" else 0.0
    exp_r = min(1.0, float(exposure_usd) / eq)
    vec = [
        max(-1.0, min(1.0, ur)),
        max(-1.0, min(1.0, dd_frac * 4.0)),
        m1,
        m5,
        trend_e,
        t15,
        vol,
        hold,
        align,
        r1,
        r2,
        r3,
        math.tanh(math.log1p(eq) / 12.0),
        max(-1.0, min(1.0, (float(portfolio_drawdown) - 0.5) * 2.0)),
        exp_r,
        max(-1.0, min(1.0, float(portfolio_vol) * 10.0)),
    ]
    assert len(vec) == DQN_STATE_DIM
    return vec


def predict_q_values(state: list[float], rc: dict[str, Any]) -> np.ndarray:
    w = weights_from_runtime(rc)
    x = np.asarray(state, dtype=np.float64).reshape(-1)
    if x.shape[0] != DQN_STATE_DIM:
        return np.zeros(N_ACTIONS, dtype=np.float64)
    q, _ = forward_q(x, w)
    return q


def choose_dqn_action(rc: dict[str, Any], state: list[float], *, epsilon: float) -> ActionName:
    if len(state) != DQN_STATE_DIM:
        return "HOLD"
    if random.random() < float(epsilon):
        return random.choice(list(RL_ACTIONS))
    q = predict_q_values(state, rc)
    a = int(np.argmax(q))
    return IDX_TO_ACTION.get(a, "HOLD")  # type: ignore[return-value]


def push_experience(
    rc: dict[str, Any],
    state: list[float],
    action: ActionName,
    reward: float,
    next_state: list[float],
    done: bool,
    *,
    max_buffer: int,
) -> dict[str, Any]:
    raw = rc.get("rl_dqn")
    meta: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    meta.update(weights_to_runtime(weights_from_runtime(rc)))
    buf = list(meta.get("buffer") or [])
    buf.append(
        {
            "s": [float(x) for x in state],
            "a": ACTION_TO_IDX.get(str(action), 0),
            "r": float(reward),
            "s2": [float(x) for x in next_state],
            "done": bool(done),
        }
    )
    if len(buf) > max_buffer:
        buf = buf[-max_buffer:]
    meta["buffer"] = buf
    out = dict(rc)
    out["rl_dqn"] = meta
    return out


def train_dqn_from_buffer(
    rc: dict[str, Any],
    *,
    gamma: float,
    lr: float,
    max_steps: int,
) -> dict[str, Any]:
    raw = rc.get("rl_dqn")
    if not isinstance(raw, dict):
        return rc
    buf = list(raw.get("buffer") or [])
    if len(buf) < 1:
        return rc
    w = weights_from_runtime(rc)
    rng = random.Random()
    n_updates = max(1, int(max_steps))
    for _ in range(n_updates):
        sample = buf[rng.randrange(len(buf))]
        s = np.asarray(sample["s"], dtype=np.float64).reshape(-1)
        if s.shape[0] != DQN_STATE_DIM:
            continue
        a = int(sample["a"])
        r = float(sample["r"])
        s2 = np.asarray(sample["s2"], dtype=np.float64).reshape(-1)
        if s2.shape[0] != DQN_STATE_DIM:
            s2 = np.zeros(DQN_STATE_DIM, dtype=np.float64)
        done = bool(sample["done"])
        q2, _ = forward_q(s2, w)
        max_next = float(np.max(q2)) if not done else 0.0
        target = r + float(gamma) * max_next
        _, cache = forward_q(s, w)
        w = backward_q(w, cache, a, target, lr=lr)
    out = dict(rc)
    meta = dict(raw)
    meta.update(weights_to_runtime(w))
    out["rl_dqn"] = meta
    return out


def action_name_to_idx(name: ActionName) -> int:
    return ACTION_TO_IDX.get(str(name), 0)
