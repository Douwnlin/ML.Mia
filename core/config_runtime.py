from core.currency_display import DEFAULT_DISPLAY_CURRENCY

LIMITS = {
    "size_multiplier": (0.15, 1.5),
    "confidence_threshold": (0.5, 0.95),
    "cooldown": (60, 1800),
    "max_concurrent_positions": (1, 5),
    "calibration_error_max": (0.06, 0.55),
    "calibration_error_min_bucket_n": (5, 80),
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
        # Block entries when |confidence − bucket_win_rate| exceeds this (bucket must have min samples).
        "calibration_error_block_enabled": True,
        "calibration_error_max": 0.22,
        "calibration_error_min_bucket_n": 12,
        # Dynamic strategy registry + selector (core/strategy_selector_engine.py)
        "dynamic_strategy_enabled": True,
        "strategy_lock_min_trades": 3,
        "strategy_lock_dd_unlock": 0.025,
        "strategy_score_floor": 0.12,
        "strategy_recent_wr_cutoff": 0.38,
        "strategy_min_exec_confidence": 0.12,
        "strategy_adapt_wr_floor": 0.34,
        "strategy_adapt_min_trades": 10,
        "disabled_strategies": [],
        # Multi-strategy blend + forward regime + capital allocator
        "regime_predict_enabled": True,
        "strategy_blending_enabled": True,
        "blend_top_k": 3,
        "blend_disagreement_threshold": 1.0,
        "blend_opposing_signal_threshold": 0.18,
        "strategy_allocator_enabled": True,
        "regime_mismatch_size_factor": 0.88,
        # Hard capital guard (see core/capital_guard.py): min free balance before BUY; capital_safe_mode set by sim loop.
        "capital_min_buffer_usd": 0.0,
        "capital_safe_mode": False,
        # Minimum order quantity (base asset units) after precision floor; 0 = disabled.
        # Full position liquidations are exempt on SELL so the book can still flatten.
        "min_trade_quantity": 0.0,
        # Post-sell re-entry gate (replaces time-based re-entry cooldown when enabled)
        "reentry_gating_enabled": True,
        "reentry_dip_base_threshold": 0.015,
        "reentry_vol_threshold_multiplier": 0.35,
        "reentry_vol_threshold_cap": 0.04,
        "reentry_bounce_confidence_threshold": 0.72,
        "reentry_downtrend_15m_threshold": -0.35,
        "reentry_chop_block_enabled": True,
        "reentry_chop_range_ratio_max": 0.006,
        # Entry Quality Score — grading, dynamic size, floor reject (grade C)
        "entry_quality_enabled": True,
        "entry_quality_trade_floor": 0.60,
        "entry_quality_sizing_mode": "smooth",
        "entry_quality_smooth_min_mult": 0.2,
        "entry_quality_smooth_max_mult": 1.0,
        "entry_quality_grade_aplus_min": 0.85,
        "entry_quality_grade_a_min": 0.70,
        "entry_quality_tier_mult_aplus": 1.0,
        "entry_quality_tier_mult_a": 0.7,
        "entry_quality_tier_mult_b": 0.3,
        "entry_quality_sizing_log_max": 500,
        "entry_quality_outcomes_log_max": 500,
        "entry_quality_w_bounce": 0.4,
        "entry_quality_w_regime": 0.35,
        "entry_quality_w_volatility": 0.25,
        # Position sizing guardrails + linear stability scaling
        "sizing_guardrails_enabled": True,
        "sizing_use_config_portfolio_cap": True,
        "sizing_max_portfolio_exposure_pct": 0.75,
        "sizing_max_base_trade_pct": 0.35,
        "sizing_min_trade_pct": 0.12,
        "sizing_linear_stability_enabled": True,
        "sizing_block_new_below_stability": False,
        "sizing_stability_block_threshold": 0.4,
        # Drawdown → stability (EMA-smoothed), sizing & PROTECTION gate
        "drawdown_stability_enabled": True,
        "drawdown_stability_smooth_alpha": 0.25,
        "drawdown_defensive_threshold": 0.15,
        "drawdown_protection_threshold": 0.20,
        "drawdown_defensive_size_mult": 0.65,
        "drawdown_protection_block_entries": True,
        "drawdown_protection_allow_sim": False,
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
    out["calibration_error_block_enabled"] = bool(out.get("calibration_error_block_enabled", True))
    lo, hi = LIMITS["calibration_error_max"]
    out["calibration_error_max"] = float(min(max(float(out.get("calibration_error_max", 0.22)), lo), hi))
    lo_n, hi_n = LIMITS["calibration_error_min_bucket_n"]
    out["calibration_error_min_bucket_n"] = int(min(max(int(out.get("calibration_error_min_bucket_n", 12)), lo_n), hi_n))
    out["dynamic_strategy_enabled"] = bool(out.get("dynamic_strategy_enabled", True))
    out["strategy_lock_min_trades"] = int(min(max(int(out.get("strategy_lock_min_trades", 3)), 1), 50))
    out["strategy_lock_dd_unlock"] = float(min(max(float(out.get("strategy_lock_dd_unlock", 0.025)), 0.005), 0.2))
    out["strategy_score_floor"] = float(min(max(float(out.get("strategy_score_floor", 0.12)), 0.02), 0.5))
    out["strategy_recent_wr_cutoff"] = float(min(max(float(out.get("strategy_recent_wr_cutoff", 0.38)), 0.15), 0.65))
    out["strategy_min_exec_confidence"] = float(min(max(float(out.get("strategy_min_exec_confidence", 0.12)), 0.0), 0.5))
    out["strategy_adapt_wr_floor"] = float(min(max(float(out.get("strategy_adapt_wr_floor", 0.34)), 0.15), 0.55))
    out["strategy_adapt_min_trades"] = int(min(max(int(out.get("strategy_adapt_min_trades", 10)), 3), 200))
    _ds = out.get("disabled_strategies")
    out["disabled_strategies"] = [str(x).lower() for x in _ds] if isinstance(_ds, list) else []
    out["regime_predict_enabled"] = bool(out.get("regime_predict_enabled", True))
    out["strategy_blending_enabled"] = bool(out.get("strategy_blending_enabled", True))
    out["blend_top_k"] = int(min(max(int(out.get("blend_top_k", 3)), 1), 5))
    out["blend_disagreement_threshold"] = float(
        min(max(float(out.get("blend_disagreement_threshold", 1.0)), 0.4), 2.0)
    )
    out["blend_opposing_signal_threshold"] = float(
        min(max(float(out.get("blend_opposing_signal_threshold", 0.18)), 0.08), 0.55)
    )
    out["strategy_allocator_enabled"] = bool(out.get("strategy_allocator_enabled", True))
    out["regime_mismatch_size_factor"] = float(
        min(max(float(out.get("regime_mismatch_size_factor", 0.88)), 0.35), 1.0)
    )
    out["capital_min_buffer_usd"] = float(
        max(0.0, min(float(out.get("capital_min_buffer_usd", 0.0)), 1.0e9))
    )
    out["capital_safe_mode"] = bool(out.get("capital_safe_mode", False))
    out["min_trade_quantity"] = float(max(0.0, min(float(out.get("min_trade_quantity", 0.0)), 1.0e12)))
    _dc = str(out.get("display_currency") or DEFAULT_DISPLAY_CURRENCY).strip().upper()
    out["display_currency"] = _dc[:3] if len(_dc) >= 3 else DEFAULT_DISPLAY_CURRENCY
    _fxd = out.get("display_fx_per_usd")
    if _fxd is not None:
        try:
            out["display_fx_per_usd"] = float(max(1e-9, min(float(_fxd), 1.0e6)))
        except (TypeError, ValueError):
            out["display_fx_per_usd"] = None
    out["reentry_gating_enabled"] = bool(out.get("reentry_gating_enabled", True))
    out["reentry_dip_base_threshold"] = float(
        max(0.005, min(float(out.get("reentry_dip_base_threshold", 0.015)), 0.08))
    )
    out["reentry_vol_threshold_multiplier"] = float(
        max(0.0, min(float(out.get("reentry_vol_threshold_multiplier", 0.5)), 5.0))
    )
    out["reentry_vol_threshold_cap"] = float(
        max(0.01, min(float(out.get("reentry_vol_threshold_cap", 0.04)), 0.15))
    )
    out["reentry_bounce_confidence_threshold"] = float(
        max(0.5, min(float(out.get("reentry_bounce_confidence_threshold", 0.72)), 0.95))
    )
    out["reentry_downtrend_15m_threshold"] = float(
        min(-0.0005, float(out.get("reentry_downtrend_15m_threshold", -0.35)))
    )
    out["reentry_chop_block_enabled"] = bool(out.get("reentry_chop_block_enabled", True))
    out["reentry_chop_range_ratio_max"] = float(
        max(0.001, min(float(out.get("reentry_chop_range_ratio_max", 0.0045)), 0.05))
    )
    out["entry_quality_enabled"] = bool(out.get("entry_quality_enabled", True))
    out["entry_quality_trade_floor"] = float(
        max(0.45, min(float(out.get("entry_quality_trade_floor", 0.60)), 0.85))
    )
    _eq_mode = str(out.get("entry_quality_sizing_mode", "smooth")).lower()
    out["entry_quality_sizing_mode"] = "tier" if _eq_mode == "tier" else "smooth"
    out["entry_quality_smooth_min_mult"] = float(
        max(0.05, min(float(out.get("entry_quality_smooth_min_mult", 0.2)), 0.95))
    )
    out["entry_quality_smooth_max_mult"] = float(
        max(0.2, min(float(out.get("entry_quality_smooth_max_mult", 1.0)), 1.0))
    )
    if out["entry_quality_smooth_min_mult"] > out["entry_quality_smooth_max_mult"]:
        out["entry_quality_smooth_min_mult"] = out["entry_quality_smooth_max_mult"]
    out["entry_quality_grade_aplus_min"] = float(
        max(0.75, min(float(out.get("entry_quality_grade_aplus_min", 0.85)), 0.98))
    )
    out["entry_quality_grade_a_min"] = float(
        max(0.55, min(float(out.get("entry_quality_grade_a_min", 0.70)), 0.9))
    )
    if out["entry_quality_grade_a_min"] > out["entry_quality_grade_aplus_min"]:
        out["entry_quality_grade_a_min"] = out["entry_quality_grade_aplus_min"] - 0.05
    out["entry_quality_tier_mult_aplus"] = float(
        max(0.5, min(float(out.get("entry_quality_tier_mult_aplus", 1.0)), 1.0))
    )
    out["entry_quality_tier_mult_a"] = float(
        max(0.2, min(float(out.get("entry_quality_tier_mult_a", 0.7)), 1.0))
    )
    out["entry_quality_tier_mult_b"] = float(
        max(0.05, min(float(out.get("entry_quality_tier_mult_b", 0.3)), 1.0))
    )
    out["entry_quality_sizing_log_max"] = int(
        min(max(int(out.get("entry_quality_sizing_log_max", 500)), 50), 5000)
    )
    out["entry_quality_outcomes_log_max"] = int(
        min(max(int(out.get("entry_quality_outcomes_log_max", 500)), 50), 5000)
    )
    out["entry_quality_w_bounce"] = float(
        max(0.05, min(float(out.get("entry_quality_w_bounce", 0.4)), 0.7))
    )
    out["entry_quality_w_regime"] = float(
        max(0.05, min(float(out.get("entry_quality_w_regime", 0.35)), 0.7))
    )
    out["entry_quality_w_volatility"] = float(
        max(0.05, min(float(out.get("entry_quality_w_volatility", 0.25)), 0.7))
    )
    out["sizing_guardrails_enabled"] = bool(out.get("sizing_guardrails_enabled", True))
    out["sizing_use_config_portfolio_cap"] = bool(out.get("sizing_use_config_portfolio_cap", True))
    out["sizing_max_portfolio_exposure_pct"] = float(
        max(0.5, min(float(out.get("sizing_max_portfolio_exposure_pct", 0.75)), 0.95))
    )
    out["sizing_max_base_trade_pct"] = float(
        max(0.15, min(float(out.get("sizing_max_base_trade_pct", 0.35)), 0.5))
    )
    out["sizing_min_trade_pct"] = float(
        max(0.05, min(float(out.get("sizing_min_trade_pct", 0.12)), 0.25))
    )
    if out["sizing_min_trade_pct"] > out["sizing_max_base_trade_pct"]:
        out["sizing_min_trade_pct"] = out["sizing_max_base_trade_pct"] * 0.5
    out["sizing_linear_stability_enabled"] = bool(out.get("sizing_linear_stability_enabled", True))
    out["sizing_block_new_below_stability"] = bool(out.get("sizing_block_new_below_stability", False))
    out["sizing_stability_block_threshold"] = float(
        max(0.15, min(float(out.get("sizing_stability_block_threshold", 0.4)), 0.6))
    )
    out["drawdown_stability_enabled"] = bool(out.get("drawdown_stability_enabled", True))
    out["drawdown_stability_smooth_alpha"] = float(
        max(0.05, min(float(out.get("drawdown_stability_smooth_alpha", 0.25)), 0.95))
    )
    out["drawdown_defensive_threshold"] = float(
        max(0.03, min(float(out.get("drawdown_defensive_threshold", 0.15)), 0.5))
    )
    out["drawdown_protection_threshold"] = float(
        max(0.05, min(float(out.get("drawdown_protection_threshold", 0.20)), 0.6))
    )
    if out["drawdown_protection_threshold"] <= out["drawdown_defensive_threshold"]:
        out["drawdown_protection_threshold"] = min(0.6, out["drawdown_defensive_threshold"] + 0.02)
    out["drawdown_defensive_size_mult"] = float(
        max(0.2, min(float(out.get("drawdown_defensive_size_mult", 0.65)), 1.0))
    )
    out["drawdown_protection_block_entries"] = bool(out.get("drawdown_protection_block_entries", True))
    out["drawdown_protection_allow_sim"] = bool(out.get("drawdown_protection_allow_sim", False))
    return out
