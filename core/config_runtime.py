LIMITS = {
    "size_multiplier": (0.15, 1.5),
    "confidence_threshold": (0.5, 0.95),
    "cooldown": (60, 1800),
    "max_concurrent_positions": (1, 5),
}


def default_runtime_config() -> dict:
    return {
        "size_multiplier": 1.0,
        "confidence_threshold": 0.7,
        "cooldown": 150,
        "max_concurrent_positions": 5,
        "trading_enabled": True,
        # Position management (sim): risk cap, stops, trailing, optional partial strategy exits
        "position_mgmt_enabled": True,
        "risk_per_trade_pct": 0.01,
        "stop_loss_pct": 0.02,
        "trailing_stop_pct": 0.02,
        "take_profit_pct": 0.0,
        "partial_exit_fraction": 1.0,
        # ML exit timing (runs after hard stops / trailing; never overrides them)
        "ml_exit_enabled": True,
        "ml_exit_confidence_high": 0.7,
        "ml_exit_confidence_low": 0.3,
        "ml_exit_partial_fraction": 0.5,
        "ml_exit_learning_rate": 0.05,
        "ml_exit_online_learning": True,
        # Reward shaping (profit vs path drawdown) for ML / RL training targets
        "reward_shaping_enabled": True,
        "reward_drawdown_coef": 0.5,
        "reward_time_coef": 0.01,
        "reward_alignment_coef": 2.0,
        "reward_normalize_scale": 10.0,
        # Tabular Q-learning exit policy (optional; still after hard stops / trailing)
        "rl_exit_enabled": False,
        "rl_exit_epsilon": 0.1,
        "rl_exit_alpha": 0.1,
        "rl_exit_gamma": 0.9,
        "rl_exit_max_q_entries": 3000,
        # RL exit backend: "table" (tabular Q) or "dqn" (numpy MLP)
        "rl_exit_backend": "table",
        "dqn_buffer_max": 800,
        "dqn_learning_rate": 0.02,
        "dqn_train_steps": 32,
        # Layered reward: regime + portfolio + Sharpe (see core/ml/reward.py)
        "reward_layered_enabled": True,
        "reward_trade_weight": 0.6,
        "reward_sharpe_coef": 2.0,
        "rl_recent_returns_max": 50,
        # Intelligence stack (multi-agent + hierarchical + gated RL) — see core/ml/agent_stack.py
        "agent_stack_enabled": True,
        "entry_mask_max_drawdown": 0.10,
        # Master OFF by default: set rl_master_enabled True to use RL exit policy at all
        "rl_master_enabled": False,
        # RL exit policy must pass gates to actually close (shadow / offline phases stay safe)
        "rl_exit_execution_enabled": False,
        "rl_shadow_mode": False,
        "rl_execution_min_stability": 0.85,
        "rl_execution_max_drawdown": 0.15,
    }


def clamp_runtime_config(config: dict) -> dict:
    out = dict(default_runtime_config())
    out.update(config or {})
    out["size_multiplier"] = float(min(max(float(out.get("size_multiplier", 1.0)), LIMITS["size_multiplier"][0]), LIMITS["size_multiplier"][1]))
    out["confidence_threshold"] = float(
        min(max(float(out.get("confidence_threshold", 0.7)), LIMITS["confidence_threshold"][0]), LIMITS["confidence_threshold"][1])
    )
    out["cooldown"] = int(min(max(int(out.get("cooldown", 150)), LIMITS["cooldown"][0]), LIMITS["cooldown"][1]))
    out["max_concurrent_positions"] = int(
        min(
            max(int(out.get("max_concurrent_positions", 5)), LIMITS["max_concurrent_positions"][0]),
            LIMITS["max_concurrent_positions"][1],
        )
    )
    out["trading_enabled"] = bool(out.get("trading_enabled", True))
    out["position_mgmt_enabled"] = bool(out.get("position_mgmt_enabled", True))
    out["risk_per_trade_pct"] = float(min(max(float(out.get("risk_per_trade_pct", 0.01)), 0.0001), 0.2))
    out["stop_loss_pct"] = float(min(max(float(out.get("stop_loss_pct", 0.02)), 0.001), 0.5))
    out["trailing_stop_pct"] = float(min(max(float(out.get("trailing_stop_pct", 0.02)), 0.001), 0.5))
    out["take_profit_pct"] = float(max(float(out.get("take_profit_pct", 0.0)), 0.0))
    pe = float(out.get("partial_exit_fraction", 1.0))
    out["partial_exit_fraction"] = min(max(pe, 0.01), 1.0)
    out["ml_exit_enabled"] = bool(out.get("ml_exit_enabled", True))
    out["ml_exit_confidence_high"] = float(
        min(max(float(out.get("ml_exit_confidence_high", 0.7)), 0.51), 0.99)
    )
    out["ml_exit_confidence_low"] = float(min(max(float(out.get("ml_exit_confidence_low", 0.3)), 0.01), 0.49))
    _hi = float(out["ml_exit_confidence_high"])
    _lo = float(out["ml_exit_confidence_low"])
    if _lo >= _hi:
        out["ml_exit_confidence_low"] = max(0.01, _hi - 0.1)
    out["ml_exit_partial_fraction"] = min(max(float(out.get("ml_exit_partial_fraction", 0.5)), 0.05), 1.0)
    out["ml_exit_learning_rate"] = min(max(float(out.get("ml_exit_learning_rate", 0.05)), 0.001), 0.5)
    out["ml_exit_online_learning"] = bool(out.get("ml_exit_online_learning", True))
    out["reward_shaping_enabled"] = bool(out.get("reward_shaping_enabled", True))
    out["reward_drawdown_coef"] = float(min(max(float(out.get("reward_drawdown_coef", 0.5)), 0.0), 5.0))
    out["reward_time_coef"] = float(min(max(float(out.get("reward_time_coef", 0.01)), 0.0), 1.0))
    out["reward_alignment_coef"] = float(min(max(float(out.get("reward_alignment_coef", 2.0)), 0.0), 10.0))
    out["reward_normalize_scale"] = float(min(max(float(out.get("reward_normalize_scale", 10.0)), 1.0), 100.0))
    out["rl_exit_enabled"] = bool(out.get("rl_exit_enabled", False))
    out["rl_exit_epsilon"] = float(min(max(float(out.get("rl_exit_epsilon", 0.1)), 0.0), 0.5))
    out["rl_exit_alpha"] = float(min(max(float(out.get("rl_exit_alpha", 0.1)), 0.001), 0.5))
    out["rl_exit_gamma"] = float(min(max(float(out.get("rl_exit_gamma", 0.9)), 0.0), 0.999))
    out["rl_exit_max_q_entries"] = int(min(max(int(out.get("rl_exit_max_q_entries", 3000)), 100), 50000))
    _be = str(out.get("rl_exit_backend", "table")).lower()
    out["rl_exit_backend"] = "dqn" if _be == "dqn" else "table"
    out["dqn_buffer_max"] = int(min(max(int(out.get("dqn_buffer_max", 800)), 50), 20000))
    out["dqn_learning_rate"] = float(min(max(float(out.get("dqn_learning_rate", 0.02)), 1e-5), 0.5))
    out["dqn_train_steps"] = int(min(max(int(out.get("dqn_train_steps", 32)), 1), 512))
    out["reward_layered_enabled"] = bool(out.get("reward_layered_enabled", True))
    out["reward_trade_weight"] = float(min(max(float(out.get("reward_trade_weight", 0.6)), 0.0), 1.0))
    out["reward_sharpe_coef"] = float(min(max(float(out.get("reward_sharpe_coef", 2.0)), 0.0), 20.0))
    out["rl_recent_returns_max"] = int(min(max(int(out.get("rl_recent_returns_max", 50)), 10), 500))
    out["agent_stack_enabled"] = bool(out.get("agent_stack_enabled", True))
    out["entry_mask_max_drawdown"] = float(min(max(float(out.get("entry_mask_max_drawdown", 0.1)), 0.0), 0.5))
    out["rl_master_enabled"] = bool(out.get("rl_master_enabled", False))
    out["rl_exit_execution_enabled"] = bool(out.get("rl_exit_execution_enabled", False))
    out["rl_shadow_mode"] = bool(out.get("rl_shadow_mode", False))
    out["rl_execution_min_stability"] = float(min(max(float(out.get("rl_execution_min_stability", 0.85)), 0.0), 1.0))
    out["rl_execution_max_drawdown"] = float(min(max(float(out.get("rl_execution_max_drawdown", 0.15)), 0.0), 0.5))
    return out
