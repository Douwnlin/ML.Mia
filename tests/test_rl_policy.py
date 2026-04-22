from __future__ import annotations

import json

from core.learning_features import MIA_LEARNING_FEATURE_DIM
from core.rl_policy import compute_trade_rl_reward, predict_policy_scores


def test_compute_trade_rl_reward_uses_drawdown_penalty():
    t = {
        "pnl": 10.0,
        "entry": 100.0,
        "mae_pct": 0.01,
        "features_json": json.dumps({"closed_notional_usd": 1000.0}),
        "side": "long",
    }
    r = compute_trade_rl_reward(t)
    assert r < 10.0


def test_policy_neutral_without_samples(monkeypatch, tmp_path):
    monkeypatch.setattr("core.persistence.DB_PATH", tmp_path / "rl.db")
    from core.persistence import init_db

    init_db()
    z = [0.0] * MIA_LEARNING_FEATURE_DIM
    s = predict_policy_scores(z, "SIM")
    assert s["BUY"] == 0.5 and s["SELL"] == 0.5
