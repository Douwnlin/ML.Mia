/**
 * Documented config keys — keep aligned with Python:
 * - External POST body `config`: `core/external_decision_config.py` (snake_case after clamp)
 * - Sim `runtime_config`: `core/config_runtime.py` (`default_runtime_config` + `clamp_runtime_config`)
 */

/** Keys returned by `clamp_external_request_config` (use camelCase aliases in JSON per API docs). */
export const EXTERNAL_DECISION_CONFIG_KEYS = [
  "max_position_size",
  "position_size_multiplier",
  "min_trade_confidence",
  "min_entry_quality",
  "min_confidence_to_buy_paper",
  "min_confidence_to_buy_live",
  "auto_config_enabled",
  "auto_config_aggressiveness",
  "score_threshold",
  "mean_reversion_z",
  "momentum_threshold",
  "rsi_overbought",
  "rsi_oversold",
  "take_profit_pct",
  "stop_loss_pct",
  "tpsl_adaptive_enabled",
  "risk_per_trade_pct",
  "size_multiplier",
  "confidence_threshold",
  "block_buys",
  "block_sells",
  "multi_agent_enabled",
  "multi_agent_mode",
  "multi_agent_min_agent_confidence",
  "multi_agent_min_selection_score",
  "min_confidence_to_buy",
  "pwin_threshold",
] as const;

/** Subset of high-impact `runtime_config` keys for UI hints (full set is large — use JSON editor). */
export const RUNTIME_CONFIG_HINT_KEYS = [
  "size_multiplier",
  "confidence_threshold",
  "risk_per_trade_pct",
  "stop_loss_pct",
  "take_profit_pct",
  "trailing_stop_pct",
  "tpsl_adaptive_enabled",
  "trading_enabled",
  "multi_agent_enabled",
  "auto_config_enabled",
  "rl_master_enabled",
  "rl_exit_enabled",
  "ml_exit_enabled",
  "dynamic_strategy_enabled",
  "strategy_blending_enabled",
  "regime_predict_enabled",
  "pwin_retrain_every_n",
] as const;
