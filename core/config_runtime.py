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
        # Adaptive TP/SL from MFE/MAE + expectancy grid (opt-in; see core/exit_optimization.py)
        "tpsl_adaptive_enabled": False,
        "tpsl_adaptive_apply_on_entry": True,
        "tpsl_adaptive_write_config": False,
        "tpsl_adaptive_every_n_trades": 50,
        "tpsl_adaptive_lookback": 250,
        "tpsl_adaptive_min_trades": 20,
        "tpsl_adaptive_min_per_bucket": 8,
        "tpsl_mfe_quantile": 0.75,
        "tpsl_mae_quantile": 0.85,
        "tpsl_tp_of_mfe_scale": 0.78,
        "tpsl_sl_of_mae_scale": 0.88,
        "tpsl_expectancy_grid_enabled": True,
        "tpsl_grid_tp_min": 0.01,
        "tpsl_grid_tp_max": 0.03,
        "tpsl_grid_sl_min": 0.005,
        "tpsl_grid_sl_max": 0.02,
        "tpsl_grid_step": 0.0025,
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
        "entry_quality_trade_floor": 0.45,
        "entry_quality_sizing_mode": "smooth",
        "entry_quality_smooth_min_mult": 0.2,
        "entry_quality_smooth_max_mult": 1.0,
        "entry_quality_grade_aplus_min": 0.75,
        "entry_quality_grade_a_min": 0.60,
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
        # Dynamic asset rotation (sim / live): rank symbols, gate new entries, exploration slot
        "asset_rotation_enabled": False,
        "asset_rotation_interval_sec": 900,
        "asset_rotation_max_active": 5,
        "asset_rotation_min_active": 3,
        "asset_rotation_core_slots": 4,
        "asset_rotation_trade_lookback": 400,
        "asset_rotation_scan_universe": 0,
        "asset_rotation_exploration_enabled": True,
        "asset_rotation_exploration_vol_weight": 1.0,
        "asset_rotation_sticky_bonus": 0.04,
        "asset_rotation_w_performance": 0.42,
        "asset_rotation_w_trend": 0.28,
        "asset_rotation_w_vol": 0.15,
        "asset_rotation_w_drawdown_pen": 0.20,
        "asset_rotation_w_loss_streak": 0.12,
        "asset_rotation_vol_target": 0.018,
        "asset_rotation_vol_span": 0.025,
        "asset_rotation_pnl_scale": 15.0,
        "asset_rotation_min_trades_for_perf": 3,
        "asset_rotation_disable_cooldown_sec": 3600,
        "asset_rotation_disable_loss_streak": 4,
        "asset_rotation_disable_min_wr": 0.28,
        "asset_rotation_disable_min_trades": 8,
        "asset_rotation_disable_recent_pnl": -80.0,
        "asset_rotation_disable_score_below": 0.12,
        "asset_rotation_dd_scale": 2.5,
        "asset_rotation_loss_streak_scale": 0.14,
        # Expectancy auto-config (core/auto_configuration.py); off by default
        "asset_selection_sensitivity": 1.0,
        "auto_config_enabled": False,
        "auto_config_every_n_trades": 50,
        "auto_config_lookback_trades": 250,
        "auto_config_min_trades_per_regime": 25,
        "auto_config_max_step_pct": 0.10,
        "auto_config_ema_alpha": 0.35,
        "auto_config_walk_forward_frac": 0.25,
        "auto_config_min_expectancy_delta": 0.00005,
        "auto_config_t_stat_min": 0.8,
        "auto_config_pending_trades": 0,
        "agent_config_table": {},
        "auto_config_metrics": {},
        "auto_config_safety_snapshot": {},
        "auto_config_revert_snapshot": {},
        # Sim entry recovery gate (confidence vs ensemble conf) — not failsafe / not drawdown STOP
        "recovery_gate_conf_normal": 0.70,
        "recovery_gate_conf_high_vol": 0.80,
        "recovery_gate_conf_stable": 0.60,
        "recovery_gate_volatility_high": 0.032,
        "recovery_gate_stability_loose_above": 0.78,
        "recovery_gate_conf_recovery_state_min": 0.78,
        "recovery_gate_bump_cautious": 0.05,
        "recovery_gate_bump_defensive": 0.10,
        "recovery_gate_bump_recovery": 0.15,
        # Strategy bench: needs this many recent trades before a losing strategy is paused (SIM);
        # losses older than the window stop counting, so a bench always expires.
        "strategy_gate_min_trades": 10,
        "strategy_gate_window_days": 7,
        # Paper-only minimum order (USD). LIVE/SANDBOX keep sizing_min_trade_pct.
        "sizing_min_trade_usd_sim": 10.0,
        # Exchange fee per side used by the paper fills (0.005 = Coinbase entry-level EU taker)
        "exec_fee_rate": 0.005,
        # Swing engine (core/swing_engine.py) — paper trading only
        "swing_enabled": True,
        "swing_target_vol": 0.15,
        # Risk budget is split over this many markets; 0 = as many as are selected (at least 5)
        "swing_slots": 0,
        # Funds: commission, spread and currency costs per side
        "fund_fee_rate": 0.001,
        "swing_max_weight": 0.35,
        "swing_max_exposure": 0.95,
        "swing_trim_ratio": 1.25,
        # Coins fall together: the sum of (portfolio share x yearly volatility) over all coins stays below this
        "swing_crypto_risk": 0.12,
        # SIM only: part of the account that stays invested in the funds (core/core_holding.py); 0 = none
        "swing_core_share": 0.20,
        # steady: trend + ML-picked dips + partial profit target (higher win rate); trend: trend only
        "swing_profile": "steady",
        "swing_target_moves": 0.75,
        "swing_target_fraction": 0.5,
        "swing_dip_min_prob": 0.75,
        "swing_dip_max_open": 1,
        # Rest a limit order at the lower maker fee; go to market if unfilled after the wait
        "swing_limit_orders": True,
        "swing_limit_wait_hours": 6.0,
        "exec_maker_fee_rate": 0.0025,
        # Stop buying once this share of the starting money (LIVE: of the spending limit) is lost, until the user
        # starts MIA again. `loss_base`: what the paper account was worth at such a restart
        "live_max_loss": 0.20,
        "live_loss_stop": False,
        "loss_base": 0.0,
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
    out["tpsl_adaptive_enabled"] = bool(out.get("tpsl_adaptive_enabled", False))
    out["tpsl_adaptive_apply_on_entry"] = bool(out.get("tpsl_adaptive_apply_on_entry", True))
    out["tpsl_adaptive_write_config"] = bool(out.get("tpsl_adaptive_write_config", False))
    out["tpsl_adaptive_every_n_trades"] = int(min(max(int(out.get("tpsl_adaptive_every_n_trades", 50)), 1), 500))
    out["tpsl_adaptive_lookback"] = int(min(max(int(out.get("tpsl_adaptive_lookback", 250)), 50), 5000))
    out["tpsl_adaptive_min_trades"] = int(min(max(int(out.get("tpsl_adaptive_min_trades", 20)), 5), 500))
    out["tpsl_adaptive_min_per_bucket"] = int(min(max(int(out.get("tpsl_adaptive_min_per_bucket", 8)), 3), 200))
    out["tpsl_mfe_quantile"] = float(min(max(float(out.get("tpsl_mfe_quantile", 0.75)), 0.5), 0.95))
    out["tpsl_mae_quantile"] = float(min(max(float(out.get("tpsl_mae_quantile", 0.85)), 0.5), 0.95))
    out["tpsl_tp_of_mfe_scale"] = float(min(max(float(out.get("tpsl_tp_of_mfe_scale", 0.78)), 0.4), 0.95))
    out["tpsl_sl_of_mae_scale"] = float(min(max(float(out.get("tpsl_sl_of_mae_scale", 0.88)), 0.5), 0.98))
    out["tpsl_expectancy_grid_enabled"] = bool(out.get("tpsl_expectancy_grid_enabled", True))
    out["tpsl_grid_tp_min"] = float(min(max(float(out.get("tpsl_grid_tp_min", 0.01)), 0.003), 0.15))
    out["tpsl_grid_tp_max"] = float(min(max(float(out.get("tpsl_grid_tp_max", 0.03)), out["tpsl_grid_tp_min"] + 0.001), 0.25))
    out["tpsl_grid_sl_min"] = float(min(max(float(out.get("tpsl_grid_sl_min", 0.005)), 0.001), 0.12))
    out["tpsl_grid_sl_max"] = float(min(max(float(out.get("tpsl_grid_sl_max", 0.02)), out["tpsl_grid_sl_min"] + 0.001), 0.2))
    _gstep = float(out.get("tpsl_grid_step", 0.0025))
    out["tpsl_grid_step"] = float(min(max(_gstep, 0.0005), 0.02))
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
        max(0.45, min(float(out.get("entry_quality_trade_floor", 0.45)), 0.85))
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
        max(0.75, min(float(out.get("entry_quality_grade_aplus_min", 0.75)), 0.98))
    )
    out["entry_quality_grade_a_min"] = float(
        max(0.55, min(float(out.get("entry_quality_grade_a_min", 0.60)), 0.9))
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
    out["recovery_gate_conf_normal"] = float(
        max(0.5, min(float(out.get("recovery_gate_conf_normal", 0.70)), 0.92))
    )
    out["recovery_gate_conf_high_vol"] = float(
        max(0.55, min(float(out.get("recovery_gate_conf_high_vol", 0.80)), 0.95))
    )
    out["recovery_gate_conf_stable"] = float(
        max(0.45, min(float(out.get("recovery_gate_conf_stable", 0.60)), 0.85))
    )
    out["recovery_gate_volatility_high"] = float(
        max(0.012, min(float(out.get("recovery_gate_volatility_high", 0.032)), 0.12))
    )
    out["recovery_gate_stability_loose_above"] = float(
        max(0.5, min(float(out.get("recovery_gate_stability_loose_above", 0.78)), 0.98))
    )
    out["recovery_gate_conf_recovery_state_min"] = float(
        max(0.6, min(float(out.get("recovery_gate_conf_recovery_state_min", 0.78)), 0.95))
    )
    out["recovery_gate_bump_cautious"] = float(
        max(0.0, min(float(out.get("recovery_gate_bump_cautious", 0.05)), 0.25))
    )
    out["recovery_gate_bump_defensive"] = float(
        max(0.0, min(float(out.get("recovery_gate_bump_defensive", 0.10)), 0.35))
    )
    out["recovery_gate_bump_recovery"] = float(
        max(0.0, min(float(out.get("recovery_gate_bump_recovery", 0.15)), 0.45))
    )
    out["drawdown_protection_allow_sim"] = bool(out.get("drawdown_protection_allow_sim", False))
    out["asset_rotation_enabled"] = bool(out.get("asset_rotation_enabled", False))
    out["asset_rotation_interval_sec"] = float(
        max(60.0, min(float(out.get("asset_rotation_interval_sec", 900)), 86400.0))
    )
    out["asset_rotation_max_active"] = int(min(max(int(out.get("asset_rotation_max_active", 5)), 3), 5))
    out["asset_rotation_min_active"] = int(
        min(max(int(out.get("asset_rotation_min_active", 3)), 1), out["asset_rotation_max_active"])
    )
    _cs = int(out.get("asset_rotation_core_slots", out["asset_rotation_max_active"] - 1))
    out["asset_rotation_core_slots"] = min(max(_cs, 1), out["asset_rotation_max_active"])
    out["asset_rotation_trade_lookback"] = int(
        min(max(int(out.get("asset_rotation_trade_lookback", 400)), 50), 5000)
    )
    out["asset_rotation_scan_universe"] = int(
        min(max(int(out.get("asset_rotation_scan_universe", 0)), 0), 50)
    )
    out["asset_rotation_exploration_enabled"] = bool(out.get("asset_rotation_exploration_enabled", True))
    out["asset_rotation_exploration_vol_weight"] = float(
        max(0.0, min(float(out.get("asset_rotation_exploration_vol_weight", 1.0)), 5.0))
    )
    out["asset_rotation_sticky_bonus"] = float(
        max(0.0, min(float(out.get("asset_rotation_sticky_bonus", 0.04)), 0.2))
    )
    for _k, _lo, _hi in (
        ("asset_rotation_w_performance", 0.0, 1.0),
        ("asset_rotation_w_trend", 0.0, 1.0),
        ("asset_rotation_w_vol", 0.0, 1.0),
        ("asset_rotation_w_drawdown_pen", 0.0, 1.0),
        ("asset_rotation_w_loss_streak", 0.0, 1.0),
    ):
        out[_k] = float(max(_lo, min(float(out.get(_k, 0.1)), _hi)))
    out["asset_rotation_vol_target"] = float(
        max(0.001, min(float(out.get("asset_rotation_vol_target", 0.018)), 0.15))
    )
    out["asset_rotation_vol_span"] = float(
        max(0.001, min(float(out.get("asset_rotation_vol_span", 0.025)), 0.2))
    )
    out["asset_rotation_pnl_scale"] = float(
        max(1.0, min(float(out.get("asset_rotation_pnl_scale", 15.0)), 500.0))
    )
    out["asset_rotation_min_trades_for_perf"] = int(
        min(max(int(out.get("asset_rotation_min_trades_for_perf", 3)), 1), 50)
    )
    out["asset_rotation_disable_cooldown_sec"] = float(
        max(60.0, min(float(out.get("asset_rotation_disable_cooldown_sec", 3600)), 604800.0))
    )
    out["asset_rotation_disable_loss_streak"] = int(
        min(max(int(out.get("asset_rotation_disable_loss_streak", 4)), 2), 20)
    )
    out["asset_rotation_disable_min_wr"] = float(
        max(0.05, min(float(out.get("asset_rotation_disable_min_wr", 0.28)), 0.55))
    )
    out["asset_rotation_disable_min_trades"] = int(
        min(max(int(out.get("asset_rotation_disable_min_trades", 8)), 3), 200)
    )
    out["asset_rotation_disable_recent_pnl"] = float(out.get("asset_rotation_disable_recent_pnl", -80.0))
    out["asset_rotation_disable_score_below"] = float(
        max(0.0, min(float(out.get("asset_rotation_disable_score_below", 0.12)), 0.45))
    )
    out["asset_rotation_dd_scale"] = float(max(0.5, min(float(out.get("asset_rotation_dd_scale", 2.5)), 10.0)))
    out["asset_rotation_loss_streak_scale"] = float(
        max(0.01, min(float(out.get("asset_rotation_loss_streak_scale", 0.14)), 0.5))
    )
    out["asset_selection_sensitivity"] = float(
        max(0.6, min(float(out.get("asset_selection_sensitivity", 1.0)), 1.6))
    )
    out["auto_config_enabled"] = bool(out.get("auto_config_enabled", False))
    out["auto_config_every_n_trades"] = int(min(max(int(out.get("auto_config_every_n_trades", 50)), 5), 500))
    out["auto_config_lookback_trades"] = int(min(max(int(out.get("auto_config_lookback_trades", 250)), 50), 5000))
    out["auto_config_min_trades_per_regime"] = int(
        min(max(int(out.get("auto_config_min_trades_per_regime", 25)), 8), 200)
    )
    out["auto_config_max_step_pct"] = float(
        max(0.02, min(float(out.get("auto_config_max_step_pct", 0.10)), 0.25))
    )
    out["auto_config_ema_alpha"] = float(max(0.1, min(float(out.get("auto_config_ema_alpha", 0.35)), 0.95)))
    out["auto_config_walk_forward_frac"] = float(
        max(0.1, min(float(out.get("auto_config_walk_forward_frac", 0.25)), 0.45))
    )
    out["auto_config_min_expectancy_delta"] = float(
        max(1e-6, min(float(out.get("auto_config_min_expectancy_delta", 0.00005)), 0.01))
    )
    out["auto_config_t_stat_min"] = float(max(0.0, min(float(out.get("auto_config_t_stat_min", 0.8)), 4.0)))
    out["auto_config_pending_trades"] = int(max(0, min(int(out.get("auto_config_pending_trades", 0)), 100000)))
    _act = out.get("agent_config_table")
    out["agent_config_table"] = dict(_act) if isinstance(_act, dict) else {}
    _am = out.get("auto_config_metrics")
    out["auto_config_metrics"] = dict(_am) if isinstance(_am, dict) else {}
    _ss = out.get("auto_config_safety_snapshot")
    out["auto_config_safety_snapshot"] = dict(_ss) if isinstance(_ss, dict) else {}
    _rs = out.get("auto_config_revert_snapshot")
    out["auto_config_revert_snapshot"] = dict(_rs) if isinstance(_rs, dict) else {}
    out["strategy_gate_min_trades"] = int(min(max(int(out.get("strategy_gate_min_trades", 10)), 1), 200))
    out["strategy_gate_window_days"] = float(min(max(float(out.get("strategy_gate_window_days", 7)), 1.0), 90.0))
    out["sizing_min_trade_usd_sim"] = float(min(max(float(out.get("sizing_min_trade_usd_sim", 10.0)), 1.0), 1000.0))
    out["exec_fee_rate"] = float(min(max(float(out.get("exec_fee_rate", 0.005)), 0.0), 0.02))
    out["swing_enabled"] = bool(out.get("swing_enabled", True))
    out["swing_target_vol"] = float(min(max(float(out.get("swing_target_vol", 0.15)), 0.02), 0.40))
    out["swing_slots"] = int(min(max(int(out.get("swing_slots", 0)), 0), 20))
    out["live_max_loss"] = float(min(max(float(out.get("live_max_loss", 0.20)), 0.02), 0.90))
    out["swing_crypto_risk"] = float(min(max(float(out.get("swing_crypto_risk", 0.12)), 0.0), 1.0))
    out["swing_core_share"] = float(min(max(float(out.get("swing_core_share", 0.20)), 0.0), 0.5))
    out["loss_base"] = float(max(float(out.get("loss_base", 0.0)), 0.0))
    out["live_loss_stop"] = bool(out.get("live_loss_stop", False))
    out["fund_fee_rate"] = float(min(max(float(out.get("fund_fee_rate", 0.001)), 0.0), 0.02))
    out["swing_max_weight"] = float(min(max(float(out.get("swing_max_weight", 0.35)), 0.02), 0.50))
    out["swing_max_exposure"] = float(min(max(float(out.get("swing_max_exposure", 0.95)), 0.05), 0.95))
    out["swing_trim_ratio"] = float(min(max(float(out.get("swing_trim_ratio", 1.25)), 1.05), 5.0))
    out["swing_profile"] = "trend" if str(out.get("swing_profile", "steady")).lower() == "trend" else "steady"
    out["swing_target_moves"] = float(min(max(float(out.get("swing_target_moves", 0.75)), 0.0), 10.0))
    out["swing_target_fraction"] = float(min(max(float(out.get("swing_target_fraction", 0.5)), 0.1), 0.9))
    out["swing_dip_min_prob"] = float(min(max(float(out.get("swing_dip_min_prob", 0.75)), 0.5), 0.99))
    out["swing_dip_max_open"] = int(min(max(int(out.get("swing_dip_max_open", 1)), 0), 5))
    out["swing_limit_orders"] = bool(out.get("swing_limit_orders", True))
    out["swing_limit_wait_hours"] = float(min(max(float(out.get("swing_limit_wait_hours", 6.0)), 0.25), 20.0))
    out["exec_maker_fee_rate"] = float(min(max(float(out.get("exec_maker_fee_rate", 0.0025)), 0.0), 0.02))
    out.pop("swing_edge_gate", None)  # the ML confidence score showed no skill and can no longer block trades
    return out
