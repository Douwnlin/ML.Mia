import json
import time
import os
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from core import wake
from core.capital_guard import can_execute_buy, capital_snapshot, clamp_notional_to_spendable
from core.auto_adjust import auto_adjuster
from core.auto_response import AutoResponseEngine
from core.config_runtime import clamp_runtime_config, default_runtime_config
from core.decision_api_fields import build_latest_ensemble_api_map
from core.cooldown_engine import CooldownEngine
from core.correlation_engine import CorrelationEngine
from core.execution_engine import ExecutionEngine
from core.execution_router import ExecutionRouter
from core.ensemble_calibration import EnsembleCalibrationEngine
from core.ensemble_engine import combine as combine_ensemble
from core.ensemble_engine import standardize_signal
from core.failsafe_engine import FailSafeEngine, failsafe_trigger_cooldown_ok
from core.persistence import (
    init_db,
    load_sim_state,
    save_sim_state,
    insert_sim_trade,
    insert_sim_audit_trade,
    load_sim_trades,
    log_transaction,
    save_order,
)
from core.profit_lock import ProfitLockEngine
from core.recovery_engine import RecoveryEngine
from core.reentry_gate import (
    evaluate_reentry,
    load_reentry_states,
    mark_wait_after_sell,
    persist_reentry_states,
    reset_after_buy,
)
from core.entry_quality import entry_quality_snapshot, final_trade_grade
from core.drawdown_stability import (
    drawdown_sizing_mode,
    drawdown_sizing_note,
    smooth_drawdown_stability,
    stability_from_drawdown,
)
from core.position_sizing_guardrails import (
    build_sizing_ui_snapshot,
    get_system_stability_score_01,
    merge_sizing_notes,
    stability_sizing_note,
)
from core.replay import log_step
from core.shutdown import shutdown_bot
from core.strategy_manager import get_strategy_performance, is_strategy_allowed
from core.portfolio_brain import PortfolioBrain
from core.performance_memory import PerformanceMemory
from core.auto_timeframe import resolve_auto_timeframe
from core.drawdown import DrawdownManager
from core.execution_timeframe import normalize_execution_timeframe
from core.execution_gate import structure_confidence_adjustment
from core.meta_learner import (
    apply_meta_to_ensemble,
    default_meta_weights,
    extract_features,
    merge_meta_into_runtime,
    win_rate_last_n,
)
from core.multi_tf_features import build_multi_tf
from core.multi_tf_score import apply_multi_tf_to_ensemble, decide
from core.pipeline_tick import run_runtime_observability_tick
from data.multi_tf_fetcher import fetch_multi_tf_cached
from core.timeframe_alignment import apply_alignment_to_ensemble, dual_timeframe_alignment
from core.execution import ExecutionModel
from core.news_intelligence import NewsIntelligence
from core.oms import OrderManager
from core.sim_exchange import SimPaperExchange
from core.alerts import AlertSystem
from core.anomaly_engine import detect_anomalies
from core.logger import log_event
from core.meta_engine import select_strategy, strategy_snapshot
from core.regime_engine import (
    classify_regime,
    position_size_multiplier,
    regime_mr_bias,
    regime_momentum_bias,
)
from core.agent_learning import run_agent_learning_closed_trade
from core.auto_configuration import (
    maybe_run_auto_configuration,
    on_trade_closed_bump_auto_config_counter,
    sync_agent_auto_config_to_runtime_keys,
)
from core.feature_importance import (
    blend_meta_weights,
    record_trade_outcome,
    snapshot as feature_importance_snapshot,
)
from core.confidence_calibrator import (
    apply_to_ensemble_confidence,
    observe as calibrator_observe,
    should_reject_for_calibration_error,
    snapshot as calibrator_snapshot,
)
from core.risk_scoring import risk_weighted_decision
from core.strategy_performance_tracker import record_trade_result as dynamic_strategy_record_trade
from core.strategy_performance_tracker import snapshot_all as dynamic_strategy_perf_snapshot
from core.strategy_registry import legacy_allocation_key
from core.strategy_selector_engine import note_strategy_entry_executed, select_strategies_for_ensemble
from core.regime_predictor import predict_forward_regime
from core.strategy_blender import blend_top_strategies
from core.strategy_allocator import blended_position_multiplier, compute_capital_allocation
from core.meta_allocator import compute_allocations
from core.performance_alerts import check_performance
from core.response_memory import best_response_summary, get_best_response
from core.strategy_performance import update_performance
from core.user_alerts import check_user_rules
from core.volatility_engine import VolatilityEngine
from core.adaptive_risk import adjust_risk_usd
from core.ml.exit_timing import (
    EXIT_FEATURE_DIM,
    apply_ml_exit_online_update,
    build_exit_feature_vector,
    predict_exit_from_features,
)
from core.ml.dqn_exit import (
    DQN_STATE_DIM,
    build_dqn_state_vector,
    choose_dqn_action,
    predict_q_values,
    push_experience,
    train_dqn_from_buffer,
)
from core.ml.regime import detect_market_regime
from core.ml.reward import (
    append_rl_trade_return,
    compute_exit_reward,
    compute_layered_exit_reward,
    logistic_label_from_reward,
    normalize_reward,
)
from core.ml.agent_stack import (
    build_risk_state,
    execution_stability,
    mask_entry_on_drawdown,
    predict_entry_decision,
    predict_strategy_mode,
    rl_exit_may_execute,
)
from core.ml.rl_exit_agent import build_rl_state_key_from_position, choose_rl_action, update_q_terminal
from core.asset_rotation import maybe_refresh_asset_rotation
from core.exit_optimization import (
    on_trade_closed_update_adaptive_tpsl,
    resolve_adaptive_tpsl_for_entry,
)
from core.position_management import (
    cap_size_usd_by_risk_long,
    compute_long_exit_pnls,
    excursion_metrics_at_close,
    exit_reason_long,
    initial_stop_loss_long,
    initial_take_profit_long,
    new_position_id,
    partial_close_fraction,
    remaining_size_usd,
    update_price_excursion,
    update_trailing_stop_long,
)
from core.utils.rounding import round2
from monitoring.health_http import start_health_server_if_configured
from data.candles import load_ohlcv
from data.coinbase_markets import scan_top_liquid_pairs
from execution.exchange import get_exchange
from pipeline.swing_runner import SCALPER_FUNCTIONS, SwingBookChanged, run_swing_cycle, swing_active, swing_backoff
from core.runtime_health import set_dormant_functions
from state.market_state import MarketStateEngine
from state.scenario_labels import apply_scenario_labels
from ml.scenario_model import load_model, train_scenario_model, FEATURES
from strategies.strategy_selector import StrategySelector


def _now():
    return datetime.now(timezone.utc).isoformat()


def _quick_bar_sharpe(df) -> float:
    try:
        from quant.feature_engine import returns_from_closes, sharpe_ratio

        close = df["close"].astype(float).tail(120).tolist()
        xs = [float(x) for x in close]
        rets = returns_from_closes(xs, log_returns=True)
        if len(rets) < 15:
            return 0.0
        n = float(len(rets))
        return float(sharpe_ratio(rets, annualization_factor=n**0.5, rf_per_period=0.0))
    except Exception:
        return 0.0


def _build_open_positions_snapshot(positions: dict, price_data: dict) -> list[dict]:
    """Mark-to-market open sim positions for API/UI (unrealized PnL + exposure)."""
    out: list[dict] = []
    for sym, pos in positions.items():
        df = price_data.get(sym)
        if df is None or getattr(df, "empty", True):
            continue
        try:
            mark = float(df["close"].iloc[-1])
        except Exception:
            continue
        entry = float(pos.get("entry", 0.0) or 0.0)
        side = str(pos.get("side", "long"))
        size_usd = float(pos.get("remaining_size_usd", pos.get("size_usd", 0.0)) or 0.0)
        invested = float(pos.get("invested_amount", size_usd) or 0.0)
        qty = pos.get("quantity")
        units = float(qty) if qty is not None else (size_usd / max(entry, 1e-12))
        if entry <= 0 or units <= 0:
            continue
        current_value = float(units) * mark
        if side == "long":
            ur = (mark - entry) * units
        else:
            ur = (entry - mark) * units
        out.append(
            {
                "symbol": str(sym).replace("/", "-"),
                "side": side,
                "entry": entry,
                "entry_price": entry,
                "mark_price": mark,
                "quantity": float(units),
                "size_usd": size_usd,
                "invested_amount": invested,
                "current_value_usd": round2(current_value),
                "unrealized_pnl": float(ur),
                "opened_at": pos.get("timestamp"),
                "position_id": pos.get("position_id"),
                "stop_loss": pos.get("stop_loss"),
                "take_profit": pos.get("take_profit"),
                "trailing_stop": pos.get("trailing_stop"),
                "highest_price": pos.get("highest_price"),
                "ml_exit": pos.get("ml_exit"),
            }
        )
    return out


def _load_ohlcv_execution(symbol: str, timeframe_setting: str):
    """Fetch OHLCV for the sim loop; when *auto*, pick 1m/5m/15m from recent 1m volatility."""
    if timeframe_setting != "auto":
        return load_ohlcv(symbol=symbol, timeframe=timeframe_setting, limit=300), timeframe_setting
    df1 = load_ohlcv(symbol=symbol, timeframe="1m", limit=300)
    resolved = resolve_auto_timeframe(df1)
    if resolved == "1m":
        return df1, resolved
    return load_ohlcv(symbol=symbol, timeframe=resolved, limit=300), resolved


def _load_or_train_model(df):
    try:
        return load_model()
    except Exception:
        return train_scenario_model(df)


def _predict_scenario(model, row):
    X = row[FEATURES]
    pred = model.predict(X)[0]
    conf = None
    if hasattr(model, "predict_proba"):
        proba = model.predict_proba(X)[0]
        conf = float(max(proba)) if len(proba) else None
    return pred, conf


def run_sim_loop(poll_seconds=20):
    start_health_server_if_configured("sim", "SIM_HEALTH_PORT")
    max_live_trade_size = float(os.getenv("MAX_TRADE_SIZE", "50"))
    max_live_daily_trades = int(os.getenv("MAX_DAILY_TRADES", "5"))
    init_db()
    selector = StrategySelector()
    engine = MarketStateEngine()
    brain = PortfolioBrain()
    memory = PerformanceMemory()
    _dd_managers: dict[str, Any] = {"home": None, "sim": None}
    _profit_lock_engines: dict[str, Any] = {"home": None, "sim": None}
    execution = ExecutionModel()
    news = NewsIntelligence(api_key=os.getenv("NEWS_API_KEY", ""))
    alerts = AlertSystem(
        telegram_token=os.getenv("TELEGRAM_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID"),
        email_user=os.getenv("EMAIL_USER"),
        email_pass=os.getenv("EMAIL_PASS"),
        email_to=os.getenv("EMAIL_TO"),
    )
    exchange_client = None
    oms = None
    last_trade_ts = datetime.now(timezone.utc)
    last_daily_summary_date = None
    last_dd_stop_alerted = False
    last_auto_update_ts = time.time()
    last_auto_update_trade_count = 0
    recovery_engine = RecoveryEngine()
    volatility_engine = VolatilityEngine()
    correlation_engine = CorrelationEngine()
    cooldown_engine = CooldownEngine()
    failsafe_engine = FailSafeEngine()
    execution_engine = ExecutionEngine(slippage=0.001, latency_seconds=0.1)
    sim_ex = SimPaperExchange()
    oms_sim = OrderManager(sim_ex, on_update=save_order, alert_fn=alerts.alert)
    router = ExecutionRouter(mode="SIM", exchange=sim_ex, oms=oms_sim)

    ensemble_calibration_engine = EnsembleCalibrationEngine(window=40)
    auto_response_engine = AutoResponseEngine()
    runtime_config = default_runtime_config()
    last_exchange_sync_ts = 0.0
    exchange_sync_snapshot = {}
    last_pnl_total = 0.0
    prev_iter_drawdown = 0.0
    alert_last_sent_ts: dict[str, float] = {}
    last_failsafe_trigger_ts = 0.0
    last_failsafe_errors_clear_nonce: int | None = None
    last_confidence_block_ts: dict[str, float] = {}
    _dynamic_strategy_locks: dict[str, Any] = {}

    def sync_failsafe_clear_nonce(state: dict) -> None:
        """Apply user/UI clears immediately; must run again before persist so we don't overwrite DB mid-tick."""
        nonlocal last_failsafe_errors_clear_nonce, last_failsafe_trigger_ts
        rc = state.get("runtime_config") or {}
        try:
            n = int(rc.get("failsafe_errors_clear_nonce") or 0)
        except (TypeError, ValueError):
            n = 0
        if last_failsafe_errors_clear_nonce is None:
            last_failsafe_errors_clear_nonce = n
            return
        if n != last_failsafe_errors_clear_nonce:
            failsafe_engine.reset_after_recovery()
            last_failsafe_errors_clear_nonce = n
            last_failsafe_trigger_ts = 0.0
            log_event("Failsafe error counter cleared (user request)", "INFO")

    def send_daily_summary(trades_rows, cur_equity):
        total_pnl = sum(float(t.get("pnl", 0.0)) for t in trades_rows)
        msg = (
            "Daily Summary:\n"
            f"Trades: {len(trades_rows)}\n"
            f"PnL: {total_pnl:.2f}\n"
            f"Equity: {cur_equity:.2f}"
        )
        alerts.alert("INFO", msg)

    positions = {}  # key: symbol
    last_entry_candle_ts: dict[str, str] = {}
    last_decision_candle_unix: dict[str, int] = {}
    model = None
    latest_ensemble_by_symbol: dict[str, dict] = {}

    while True:
        s = load_sim_state()
        runtime_config = clamp_runtime_config(s.get("runtime_config", runtime_config))
        sync_failsafe_clear_nonce(s)
        execution_mode_early = str(s.get("execution_mode", "SIM") or "SIM").upper()
        rc_early = s.get("runtime_config") or {}
        user_stop_early = bool(rc_early.get("user_stop_requested"))
        if str(s.get("system_status", "RUNNING")).upper() == "STOPPED":
            if (
                execution_mode_early in {"SIM", "SANDBOX"}
                and not user_stop_early
                and str(s.get("shutdown_reason", "") or "").startswith("SHUTDOWN:")
            ):
                failsafe_engine.reset_after_recovery()
                last_failsafe_trigger_ts = 0.0
                save_sim_state(
                    running=True,
                    system_status="RUNNING",
                    shutdown_reason="",
                    failsafe_snapshot={"errors": 0, "status": "RUNNING", "reason": ""},
                    updated_at=_now(),
                )
                log_event(
                    "SYSTEM_RECOVERED: failsafe cleared, error counter reset (SIM auto-recovery)",
                    "INFO",
                )
                log_event(
                    "SIM auto-recovered from automatic failsafe stop (use Stop in Bot Control to halt)",
                    "WARNING",
                )
                s = load_sim_state()
                runtime_config = clamp_runtime_config(s.get("runtime_config", runtime_config))
            else:
                wake.wait(5)
                continue
        sim_on = bool(s.get("running"))
        live_on = bool(runtime_config.get("live_session_running", False))
        execution.fee_rate = (
            float(runtime_config.get("exec_fee_rate", 0.005)) if execution_mode_early == "SIM" else 0.001
        )
        _swing_on = swing_active(s, runtime_config) and not live_on
        set_dormant_functions(SCALPER_FUNCTIONS if _swing_on else ())
        if _swing_on:
            router.set_mode("SIM")
            router.exchange = sim_ex
            router.oms = oms_sim
            try:
                run_swing_cycle(s, execution=execution, router=router, sim_ex=sim_ex, alerts=alerts)
                _wait_extra = swing_backoff(True, alerts)
            except SwingBookChanged as exc:
                log_event(str(exc), "INFO")
                _wait_extra = 0.0
            except Exception as exc:
                log_event(f"swing cycle failed: {exc}", "ERROR")
                _wait_extra = swing_backoff(False, alerts, str(exc))
            wake.wait(poll_seconds + _wait_extra)
            continue
        if not sim_on and not live_on:
            wake.wait(2)
            continue
        cooldown_engine.per_symbol_cooldown_sec = int(runtime_config.get("cooldown", 150))

        symbols = s.get("symbols", [])
        if not symbols:
            if s.get("symbol"):
                symbols = [s["symbol"]]
            else:
                wake.wait(2)
                continue
        timeframe_setting = normalize_execution_timeframe(s.get("timeframe"))
        execution_mode = str(s.get("execution_mode", "SIM") or "SIM").upper()
        router.set_mode(execution_mode)
        use_home_ledger = execution_mode == "LIVE" and live_on
        ledger_key = "home" if use_home_ledger else "sim"
        if use_home_ledger:
            equity = float(s.get("home_equity", 0.0) or 0.0)
            gain_pot = float(s.get("home_gain_pot", 0.0) or 0.0)
            starting_capital = float(s.get("home_starting_capital", 0.0) or 0.0)
        else:
            equity = float(s["equity"])
            gain_pot = float(s.get("gain_pot", 0.0) or 0.0)
            starting_capital = float(s.get("starting_capital", 0.0) or 0.0)
        max_pos_pct = float(s["max_pos_pct"])
        triggered_levels = {float(x) for x in s.get("profit_lock_triggered", [])}
        if _profit_lock_engines[ledger_key] is None:
            _profit_lock_engines[ledger_key] = ProfitLockEngine(starting_capital)
        profit_lock_engine = _profit_lock_engines[ledger_key]
        if abs(profit_lock_engine.base_capital - starting_capital) > 1e-9:
            profit_lock_engine.reset_base(starting_capital)
            triggered_levels = set()
        if _dd_managers[ledger_key] is None:
            peak = s.get("home_peak_equity") if use_home_ledger else s.get("peak_equity")
            _dd_managers[ledger_key] = DrawdownManager(peak_equity=peak)
        dd_manager = _dd_managers[ledger_key]
        # Withdrawals move cash only — add cumulative withdrawals so NAV for risk matches pre-withdrawal capital.
        cw = float(runtime_config.get("cumulative_withdrawals", 0) or 0)
        risk_nav = float(equity + gain_pot + cw)
        drawdown = dd_manager.update(risk_nav)
        drawdown_delta_risk = max(0.0, float(drawdown) - float(prev_iter_drawdown))
        dd_mode = dd_manager.get_mode(drawdown)
        _dd_stab_enabled = bool(runtime_config.get("drawdown_stability_enabled", True))
        _dd_inst_stab = float(stability_from_drawdown(drawdown)) if _dd_stab_enabled else 1.0
        try:
            _prev_dd_ema = runtime_config.get("drawdown_stability_ema")
            _prev_dd_ema_f = float(_prev_dd_ema) if _prev_dd_ema is not None else None
        except (TypeError, ValueError):
            _prev_dd_ema_f = None
        drawdown_stability_smoothed = (
            smooth_drawdown_stability(
                _dd_inst_stab,
                _prev_dd_ema_f,
                alpha=float(runtime_config.get("drawdown_stability_smooth_alpha", 0.25)),
            )
            if _dd_stab_enabled
            else 1.0
        )
        if _dd_stab_enabled:
            runtime_config["drawdown_stability_ema"] = float(drawdown_stability_smoothed)
        drawdown_sizing_mode_label = drawdown_sizing_mode(
            drawdown,
            defensive_threshold=float(runtime_config.get("drawdown_defensive_threshold", 0.15)),
            protection_threshold=float(runtime_config.get("drawdown_protection_threshold", 0.20)),
        )
        drawdown_stability_snapshot = {
            "drawdown_pct": round(float(drawdown) * 100.0, 2),
            "current_nav": float(risk_nav),
            "peak_equity": float(dd_manager.peak_equity) if dd_manager.peak_equity is not None else None,
            "stability_instantaneous": float(_dd_inst_stab),
            "stability_smoothed": float(drawdown_stability_smoothed),
            "mode": str(drawdown_sizing_mode_label),
            "legacy_dd_mode": str(dd_mode),
        }
        recovery_engine.update(risk_nav)
        recovery_drawdown = recovery_engine.drawdown()
        recovery_mode = recovery_engine.mode()
        if dd_mode == "STOP":
            # LIVE/SANDBOX: hard stop; SIM: keep running for strategy learning (no alert spam).
            if execution_mode != "SIM":
                if not last_dd_stop_alerted:
                    alerts.alert("CRITICAL", f"Trading stopped due to drawdown: {drawdown:.2%}")
                    last_dd_stop_alerted = True
            else:
                last_dd_stop_alerted = False
        else:
            last_dd_stop_alerted = False

        price_data = {}
        for i, symbol in enumerate(symbols):
            try:
                sym_df, used_tf = _load_ohlcv_execution(symbol, timeframe_setting)
                if timeframe_setting == "auto" and i == 0:
                    runtime_config["auto_execution_timeframe"] = used_tf
            except Exception as e:
                alerts.alert("CRITICAL", f"Data fetch failed for {symbol}: {str(e)}")
                failsafe_engine.log_error()
                sym_df = None
            if sym_df is not None and len(sym_df) > 50:
                price_data[symbol] = sym_df
        for symbol, sym_df in price_data.items():
            try:
                volatility_engine.update(symbol, sym_df["close"].tail(300).to_numpy())
            except Exception:
                continue
        corr_price_data = {
            symbol: sym_df["close"].tail(300).to_numpy()
            for symbol, sym_df in price_data.items()
            if sym_df is not None and not sym_df.empty
        }
        correlation_engine.update(corr_price_data)
        volatility_snapshot = {}
        for symbol in symbols:
            volatility_snapshot[symbol] = {
                "value": float(volatility_engine.volatility.get(symbol, 0.0)),
                "adjustment": float(volatility_engine.get_adjustment(symbol)),
                "level": volatility_engine.get_level(symbol),
            }
        correlation_snapshot = correlation_engine.snapshot(symbols)
        mtf_decisions: dict[str, object] = {}
        mtf_scanner_rows: list[dict] = []
        mtf_trend15_by_symbol: dict[str, float] = {}
        for sym in symbols[:5]:
            try:
                raw = fetch_multi_tf_cached(sym)
                feats = build_multi_tf(raw)
                md = decide(feats)
                mtf_decisions[sym] = md
                mtf_trend15_by_symbol[str(sym)] = float(feats.tf15m.trend_strength)
                mtf_scanner_rows.append(
                    {
                        "asset": str(sym).replace("/", "-"),
                        "score": round(float(md.combined_score), 4),
                        "mode": md.mode,
                        "weights": {k: round(float(v), 3) for k, v in md.weights.items()},
                        "alignment": dict(md.alignment),
                        "hint_action": md.action,
                    }
                )
            except Exception:
                mtf_decisions[sym] = None
        runtime_config["multi_tf_scanner"] = mtf_scanner_rows

        _rot_look = int(runtime_config.get("asset_rotation_trade_lookback", 400))
        trades_for_meta = load_sim_trades(limit=max(100, _rot_look))
        _scan_n = int(runtime_config.get("asset_rotation_scan_universe", 0) or 0)
        runtime_config, rotation_entry_set = maybe_refresh_asset_rotation(
            runtime_config,
            universe_symbols=[str(x) for x in symbols],
            volatility_snapshot=volatility_snapshot,
            trend_by_symbol=dict(mtf_trend15_by_symbol),
            trades=trades_for_meta,
            now_ts=time.time(),
            scan_assets_fn=(scan_top_liquid_pairs if _scan_n > 0 else None),
        )

        ohlcv_first = None
        for sym in symbols:
            pd_sym = price_data.get(sym)
            if pd_sym is not None and not getattr(pd_sym, "empty", True):
                ohlcv_first = pd_sym
                break
        run_runtime_observability_tick(
            symbols=[str(x) for x in symbols],
            equity=float(equity),
            positions=positions,
            cooldown_engine=cooldown_engine,
            ohlcv_df=ohlcv_first,
        )

        risk_warning = ""
        cooldown_snapshot = {"active": False, "remaining_sec": 0, "reason": "", "loss_streak": cooldown_engine.loss_streak}
        execution_snapshot = {"mode": "limit", "slippage_bps": 0.0, "fill_ratio": 1.0, "note": ""}
        failsafe_snapshot = {"errors": int(failsafe_engine.errors), "status": "RUNNING", "reason": ""}
        execution_daily_count = int(s.get("execution_daily_count", 0) or 0)
        execution_daily_date = str(s.get("execution_daily_date", "") or "")
        today_key = datetime.now(timezone.utc).date().isoformat()
        if execution_daily_date != today_key:
            execution_daily_count = 0
            execution_daily_date = today_key
        prior_failsafe = s.get("failsafe_snapshot", {}) or {}
        failsafe_engine.hydrate_from_snapshot_once(prior_failsafe)
        failsafe_engine.decay_errors(now_ts=time.time(), interval_sec=60.0, factor=0.8)
        if failsafe_engine.auto_clear_if_over_threshold():
            log_event(
                "FAILSAFE_ERRORS_AUTO_CLEARED: error count exceeded auto-clear threshold; reset to 0",
                "INFO",
            )
        if execution_mode == "LIVE":
            if exchange_client is None:
                try:
                    exchange_client = get_exchange()
                    oms = OrderManager(exchange_client, on_update=save_order, alert_fn=alerts.alert)
                    router.exchange = exchange_client
                    router.oms = oms
                except Exception as exc:
                    risk_warning = f"LIVE init failed: {str(exc)}"
                    alerts.alert("CRITICAL", f"{risk_warning}. Falling back to SANDBOX.")
                    execution_mode = "SANDBOX"
                    router.set_mode(execution_mode)
                    save_sim_state(execution_mode="SANDBOX")
            if exchange_client is not None and (time.time() - last_exchange_sync_ts) >= 180:
                exchange_sync_snapshot = router.sync()
                last_exchange_sync_ts = time.time()
        else:
            router.exchange = sim_ex
            router.oms = oms_sim
        trades = load_sim_trades()
        auto_enabled = bool(s.get("auto_adjust_enabled", True))
        should_update_auto = (
            auto_enabled
            and (
                (len(trades) - last_auto_update_trade_count) >= 50
                or (time.time() - last_auto_update_ts) >= 1800
            )
        )
        if should_update_auto:
            auto_adjuster.update_from_trades(trades)
            last_auto_update_ts = time.time()
            last_auto_update_trade_count = len(trades)
        if execution_mode == "SIM":
            strategy_perf = get_strategy_performance(
                trades,
                min_trades=int(runtime_config.get("strategy_gate_min_trades", 10)),
                window_days=float(runtime_config.get("strategy_gate_window_days", 7)),
            )
        else:
            strategy_perf = get_strategy_performance(trades)
        memory.update(trades)
        articles = news.fetch_news()
        news_scores = news.score_articles(articles)
        market_sentiment = news.classify_sentiment(news_scores)

        if model is None:
            seed_df = None
            for seed_symbol in symbols:
                try:
                    candidate_df, _ = _load_ohlcv_execution(seed_symbol, timeframe_setting)
                except Exception:
                    candidate_df = None
                if candidate_df is not None and len(candidate_df) >= 100:
                    seed_df = candidate_df
                    break
            if seed_df is None:
                wake.wait(poll_seconds)
                continue
            seed_df = engine.compute(seed_df)
            seed_df = apply_scenario_labels(seed_df)
            if seed_df is None or seed_df.empty:
                wake.wait(poll_seconds)
                continue
            model = _load_or_train_model(seed_df)

        scenarios = []
        confidences = []
        prepared = {}
        for symbol in symbols:
            df = price_data.get(symbol)
            if df is None or len(df) < 100:
                continue
            df = engine.compute(df)
            df = apply_scenario_labels(df)
            if df is None or df.empty:
                continue
            scenario, conf = _predict_scenario(model, df.tail(1))
            conf = float(conf) if conf is not None else 0.5
            scenarios.append(scenario)
            confidences.append(conf)
            prepared[symbol] = (df, scenario, conf)

        score = brain.assess_market_quality(scenarios, confidences)
        dominant_scenario = str(scenarios[0]) if scenarios else "UNKNOWN"
        brain_mode = brain.risk_mode(score)
        # Paper sim: never fully halt on "low quality" — OFF would block all trades (0 exposure / 0 slots).
        if str(execution_mode).upper() == "SIM" and brain_mode == "OFF":
            brain_mode = "DEFENSIVE"
        # Override with drawdown protection (SIM ignores full STOP so paper can keep trading)
        if dd_mode == "STOP":
            mode = brain_mode if execution_mode == "SIM" else "OFF"
        elif dd_mode == "CRITICAL":
            mode = "DEFENSIVE"
        elif dd_mode == "DEFENSIVE":
            mode = "DEFENSIVE"
        else:
            mode = brain_mode
        # NEWS OVERRIDE
        if market_sentiment == "HIGH_RISK":
            mode = "OFF"
        elif market_sentiment == "RISK_OFF":
            mode = "DEFENSIVE"
        elif market_sentiment == "RISK_ON":
            mode = mode
        else:
            mode = mode
        if bool(runtime_config.get("sizing_use_config_portfolio_cap", True)):
            max_exposure = float(equity) * float(runtime_config.get("sizing_max_portfolio_exposure_pct", 0.75))
        else:
            max_exposure = brain.allowed_exposure(mode) * equity
        # Extra reduction from drawdown (session drawdown vs peak equity — not binary shutdown)
        if dd_mode == "DEFENSIVE":
            max_exposure *= 0.5
        elif dd_mode == "CRITICAL":
            max_exposure *= 0.35
        max_positions = brain.allowed_positions(mode)
        if dd_mode == "CRITICAL":
            max_positions = min(max_positions, 1)
        max_positions = min(max_positions, int(runtime_config.get("max_concurrent_positions", 5)))

        if str(execution_mode).upper() == "SIM":
            brain.min_confidence = 0.48
        else:
            brain.min_confidence = 0.7

        wr_global = win_rate_last_n(trades_for_meta)
        reentry_states = load_reentry_states(runtime_config)

        for symbol in symbols:
            stability_01_loop = float(drawdown_stability_smoothed)
            if symbol not in prepared:
                continue
            if positions.get(symbol) is not None:
                _rrec = reentry_states.get(str(symbol))
                if _rrec and str(_rrec.get("state")) == "WAIT_FOR_REENTRY":
                    reset_after_buy(reentry_states, symbol)
            structure_conf_mult = 1.0
            df, scenario, conf = prepared[symbol]
            latest = df.iloc[-1]
            ts_raw = latest["timestamp"]
            ck = ts_raw.isoformat() if hasattr(ts_raw, "isoformat") else str(ts_raw)
            price = float(latest["close"])
            try:
                raw_mtf = fetch_multi_tf_cached(symbol)
                feats_mtf = build_multi_tf(raw_mtf)
            except Exception:
                raw_mtf = {}
                feats_mtf = None
            volatility = float(latest.get("volatility", 0.0) or 0.0) if latest.get("volatility") is not None else 0.0
            candle_volume = float(latest.get("volume", 0.0)) if latest.get("volume") is not None else 0.0
            candle_volume_notional = max(price * max(candle_volume, 0.0), 1e-12)
            regime_info = classify_regime(df)
            mia_regime = str(regime_info.get("regime", "TREND"))
            dyn_meta: dict[str, Any] = {}
            features = extract_features(df)
            if bool(runtime_config.get("regime_predict_enabled", True)):
                forward_regime = predict_forward_regime(df, features)
            else:
                forward_regime = {
                    "predicted_regime": mia_regime,
                    "confidence": 0.25,
                    "details": {},
                    "reasoning": ["regime_predict_enabled false"],
                }
            bar_sharpe = _quick_bar_sharpe(df)
            strategy_capital_mult = 1.0
            raw_votes: list = []
            if bool(runtime_config.get("dynamic_strategy_enabled", True)):
                dv, dm = select_strategies_for_ensemble(
                    df=df,
                    features=features,
                    scenario=str(scenario),
                    mia_regime=mia_regime,
                    symbol=symbol,
                    lock_state=_dynamic_strategy_locks,
                    runtime_config=runtime_config,
                    wr_global=wr_global,
                    drawdown_delta=float(drawdown_delta_risk),
                    predicted_regime=str(forward_regime.get("predicted_regime") or mia_regime),
                    regime_predict_confidence=float(forward_regime.get("confidence") or 0.0),
                )
                dyn_meta = dm
                raw_votes = list(dv)
            if not raw_votes:
                dyn_meta = dict(dyn_meta or {})
                dyn_meta["fallback_legacy"] = True
                strategy_allocations = compute_allocations(symbol=symbol, scenario=scenario, strategies=["TREND", "MR"])
                selected_strategy = select_strategy(symbol=symbol, scenario=scenario).upper()
                raw_votes = []
                for strategy_name in ["TREND", "MR"]:
                    sig_obj = selector.select_by_name(strategy_name, df)
                    standardized = standardize_signal(
                        strategy_name=strategy_name,
                        side=(sig_obj.side if sig_obj else None),
                        confidence=(sig_obj.confidence if sig_obj else 0.0),
                    )
                    w0 = float(strategy_allocations.get(strategy_name, 0.5))
                    if strategy_name == "TREND":
                        w0 *= regime_momentum_bias(mia_regime)
                    else:
                        w0 *= regime_mr_bias(mia_regime)
                    standardized.performance_weight = w0
                    raw_votes.append(standardized)
            else:
                strategy_allocations = compute_allocations(symbol=symbol, scenario=scenario, strategies=["TREND", "MR"])
                selected_strategy = select_strategy(symbol=symbol, scenario=scenario).upper()
            if (
                raw_votes
                and dyn_meta.get("dynamic")
                and bool(runtime_config.get("strategy_blending_enabled", True))
            ):
                _bs = dyn_meta.get("raw_scores") or {}
                if not _bs:
                    _bs = {k: float(v) * 100.0 for k, v in (dyn_meta.get("scores") or {}).items()}
                _br = blend_top_strategies(
                    raw_votes,
                    _bs,
                    top_k=int(runtime_config.get("blend_top_k", 3)),
                    signal_disagreement=float(runtime_config.get("blend_disagreement_threshold", 1.0)),
                    opposing_signal_threshold=float(runtime_config.get("blend_opposing_signal_threshold", 0.18)),
                )
                raw_votes = list(_br.votes)
                dyn_meta["blend"] = _br.meta
            if (
                dyn_meta.get("blend")
                and dyn_meta["blend"].get("strategies_used")
                and not dyn_meta.get("fallback_legacy")
                and bool(runtime_config.get("strategy_allocator_enabled", True))
            ):
                try:
                    _alloc = compute_capital_allocation(
                        list(dyn_meta["blend"]["strategies_used"]),
                        dyn_meta.get("strategy_confidences") or {},
                        current_regime=mia_regime,
                        predicted_regime=str(forward_regime.get("predicted_regime") or mia_regime),
                        predict_confidence=float(forward_regime.get("confidence") or 0.0),
                        bar_sharpe=bar_sharpe,
                        blend_weights=dyn_meta["blend"].get("capital_weights"),
                    )
                    strategy_capital_mult = blended_position_multiplier(
                        _alloc,
                        dyn_meta["blend"].get("capital_weights"),
                    )
                    dyn_meta["capital_allocation"] = _alloc
                except Exception:
                    strategy_capital_mult = 1.0
            if (
                str(forward_regime.get("predicted_regime") or "") != str(mia_regime)
                and float(forward_regime.get("confidence") or 0.0) > 0.52
            ):
                strategy_capital_mult *= float(runtime_config.get("regime_mismatch_size_factor", 0.88))
            cal = dict(ensemble_calibration_engine.thresholds())
            if str(execution_mode).upper() == "SIM":
                cal["buy_threshold"] = min(float(cal.get("buy_threshold", 0.18)), 0.11)
                cal["sell_threshold"] = max(float(cal.get("sell_threshold", -0.14)), -0.09)
            ensemble = combine_ensemble(raw_votes, scenario=scenario, calibration=cal, market_regime=mia_regime)
            align = dual_timeframe_alignment(symbol, df, engine)
            ensemble = apply_alignment_to_ensemble(ensemble, align)
            mw = runtime_config.get("meta_weights")
            if not isinstance(mw, dict):
                mw = default_meta_weights()
            mw_use = blend_meta_weights(mw)
            ensemble = apply_meta_to_ensemble(ensemble, features, mw_use, wr_global)
            ensemble = apply_to_ensemble_confidence(ensemble)
            md = mtf_decisions.get(symbol)
            if md is not None:
                ensemble = apply_multi_tf_to_ensemble(ensemble, md)
            ensemble = risk_weighted_decision(
                ensemble,
                expected_return=float(ensemble.get("final_signal", 0.0) or 0.0),
                confidence=float(ensemble.get("confidence", 0.0) or 0.0),
                volatility=max(volatility, 1e-6),
                drawdown_risk=max(float(drawdown), 1e-6),
                sharpe=bar_sharpe,
                regime=mia_regime,
                drawdown_delta=float(drawdown_delta_risk),
            )
            if dyn_meta.get("blend", {}).get("disagreement_no_trade"):
                ensemble = dict(ensemble)
                ensemble["action"] = "WAIT"
                ensemble["final_signal"] = 0.0
                ensemble["confidence"] = min(float(ensemble.get("confidence", 0.0) or 0.0), 0.08)
                ensemble["risk_adjusted_score"] = 0.0
                ensemble["disagreement_filter"] = True
            raw_action = str(ensemble.get("action", "WAIT")).upper()
            pos_gate = positions.get(symbol)
            # Long-only book: SELL with no open position must not open a short — execution + UI treat as WAIT.
            if pos_gate is None and raw_action == "SELL":
                sig_side = None
            else:
                sig_side = "long" if raw_action == "BUY" else "short" if raw_action == "SELL" else None
            effective_action = "WAIT" if (pos_gate is None and raw_action == "SELL") else raw_action
            reentry_snap = evaluate_reentry(
                states=reentry_states,
                symbol=symbol,
                price=float(price),
                feats=feats_mtf,
                raw=raw_mtf if isinstance(raw_mtf, dict) else {},
                runtime_config=runtime_config,
            )
            reentry_blocked = False
            if pos_gate is None and bool(runtime_config.get("reentry_gating_enabled", True)):
                if sig_side == "long" and not bool(reentry_snap.get("allow_entry", True)):
                    sig_side = None
                    effective_action = "WAIT"
                    reentry_blocked = True
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "action": "BLOCK",
                            "reason": str(reentry_snap.get("reason") or "reentry_gate"),
                        }
                    )
            dom_ens = str(ensemble.get("dominant_strategy") or selected_strategy or "TREND").upper()
            selected_for_signal = legacy_allocation_key(
                str(dyn_meta.get("strategy") or "") if dyn_meta.get("dynamic") else None,
                dom_ens,
            )
            selected_weight = float(strategy_allocations.get(selected_for_signal, 0.5))
            ensemble_conf = float(ensemble.get("confidence", 0.0) or 0.0)
            market_regime = detect_market_regime(df, volatility)
            mtf_sc = float(md.combined_score) if md is not None and hasattr(md, "combined_score") else None
            strategy_mode = predict_strategy_mode(
                scenario=str(scenario),
                market_regime=market_regime,
                bar_volatility=volatility,
                dominant_strategy=str(selected_for_signal or selected_strategy),
                mtf_score=mtf_sc,
            )
            exposure_sum_pre = sum(
                float(p.get("remaining_size_usd", p.get("size_usd", 0.0)) or 0.0)
                for p in positions.values()
            )
            risk_state = build_risk_state(
                equity=float(equity),
                drawdown=float(drawdown),
                exposure_usd=exposure_sum_pre,
                volatility=float(volatility),
                dd_mode=str(dd_mode),
            )
            entry_decision = predict_entry_decision(
                has_position=pos_gate is not None,
                raw_ensemble_action=effective_action,
                confidence=float(ensemble_conf),
                strategy_mode=strategy_mode,
            )
            entry_masked = False
            if bool(runtime_config.get("agent_stack_enabled", True)) and pos_gate is None and mask_entry_on_drawdown(
                float(drawdown), float(runtime_config.get("entry_mask_max_drawdown", 0.1))
            ):
                if sig_side == "long":
                    sig_side = None
                    effective_action = "WAIT"
                    entry_masked = True
            _vol_eng = float(volatility_snapshot.get(symbol, {}).get("value", 0.0) or 0.0)
            entry_quality_snap = entry_quality_snapshot(
                runtime_config,
                feats=feats_mtf,
                raw=raw_mtf if isinstance(raw_mtf, dict) else {},
                strategy=str(selected_for_signal or selected_strategy or "TREND"),
                mia_regime=str(mia_regime),
                regime_confidence=float(regime_info.get("confidence") or 0.5),
                scenario=str(scenario),
                forward_regime=forward_regime if isinstance(forward_regime, dict) else None,
                vol_bar=float(volatility),
                vol_engine=_vol_eng,
                decision_confidence=float(ensemble_conf),
                learning_mode=str(execution_mode),
                drawdown_at_entry=float(drawdown),
                system_stability=float(stability_01_loop),
            )
            entry_quality_snap["system_stability_score"] = float(stability_01_loop)
            entry_quality_snap["system_stability_pct"] = round(float(stability_01_loop) * 100.0, 1)
            latest_ensemble_by_symbol[symbol] = {
                "scenario": str(scenario),
                "dominant_strategy": selected_for_signal,
                "final_signal": float(ensemble.get("final_signal", 0.0) or 0.0),
                "confidence": ensemble_conf,
                "action": effective_action,
                "raw_action": raw_action,
                "disagreement": bool(ensemble.get("disagreement", False)),
                "thresholds": dict(ensemble.get("thresholds", {})),
                "meta_score": float(ensemble.get("meta_score", 0.0) or 0.0),
                "meta_win_rate": float(ensemble.get("meta_win_rate", 0.0) or 0.0),
                "tf_alignment": ensemble.get("tf_alignment"),
                "multi_tf": ensemble.get("multi_tf"),
                "strategy_mode": strategy_mode,
                "market_regime": market_regime,
                "risk_state": {
                    "equity": risk_state.equity,
                    "drawdown": risk_state.drawdown,
                    "exposure_usd": risk_state.exposure_usd,
                    "volatility": risk_state.volatility,
                    "dd_mode": risk_state.dd_mode,
                },
                "entry_agent": entry_decision,
                "entry_risk_masked": entry_masked,
                "mia_regime": regime_info,
                "forward_regime": forward_regime,
                "strategy_capital_multiplier": float(strategy_capital_mult),
                "disagreement_filter": bool(ensemble.get("disagreement_filter", False)),
                "dynamic_strategy": dyn_meta,
                "dynamic_strategy_performance": dynamic_strategy_perf_snapshot(),
                "risk_adjusted_score": float(ensemble.get("risk_adjusted_score", 0.0) or 0.0),
                "confidence_calibration": ensemble.get("confidence_calibration"),
                "reentry": reentry_snap,
                "reentry_blocked": bool(reentry_blocked),
                "entry_quality": entry_quality_snap,
                "drawdown_stability": drawdown_stability_snapshot,
                "signals": [
                    {
                        "strategy": vote.strategy,
                        "signal": float(vote.signal),
                        "confidence": float(vote.confidence),
                        "weight": float(vote.performance_weight),
                    }
                    for vote in raw_votes
                ],
            }

            log_step(
                {
                    "time": _now(),
                    "symbol": symbol,
                    "price": price,
                    "scenario": scenario,
                    "confidence": round(conf, 3),
                    "action": "CHECK",
                }
            )

            # One marker per (symbol, candle period) — dedupe by unix bar open time, not iso strings.
            try:
                candle_unix = int(pd.Timestamp(ts_raw).timestamp())
            except Exception:
                candle_unix = int(datetime.now(timezone.utc).timestamp())
            ea = effective_action
            if ea == "BUY":
                dkey = "buy"
            elif ea == "SELL":
                dkey = "sell"
            else:
                dkey = "hold"
            norm_sym = str(symbol).replace("/", "-")
            if last_decision_candle_unix.get(symbol) != candle_unix:
                last_decision_candle_unix[symbol] = candle_unix
                arr = list(runtime_config.get("chart_decisions") or [])
                arr = [
                    x
                    for x in arr
                    if not (
                        isinstance(x, dict)
                        and str(x.get("symbol", "")).replace("/", "-") == norm_sym
                        and int(x.get("timestamp") or 0) == candle_unix
                    )
                ]
                arr.append(
                    {
                        "symbol": norm_sym,
                        "timestamp": candle_unix,
                        "price": float(price),
                        "decision": dkey,
                    }
                )
                runtime_config["chart_decisions"] = arr[-400:]
                # Persist immediately so GET /chart/decisions (SQLite) matches the sim loop; otherwise
                # markers only appeared after the full loop + sleep, and the UI looked "disconnected".
                try:
                    save_sim_state(runtime_config=dict(runtime_config))
                except Exception as exc:
                    log_event(f"chart_decisions persist failed: {exc}", "WARNING")

            pos = positions.get(symbol)

            entry_ok = False
            if pos is None:
                # Advance candle key once per new bar; always recompute entry_ok when we have a signal so a
                # blocked attempt (confidence, cooldown, etc.) can retry on the next poll for the *same* candle.
                is_new_candle = last_entry_candle_ts.get(symbol) != ck
                if is_new_candle:
                    last_entry_candle_ts[symbol] = ck
                if sig_side in ("long", "short"):
                    structure_conf_mult, struct_note = structure_confidence_adjustment(df, latest)
                    if struct_note and is_new_candle:
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": price,
                                "scenario": scenario,
                                "action": "ADJUST",
                                "reason": f"Structure penalties: {struct_note} (×{structure_conf_mult:.2f})",
                            }
                        )
                    entry_ok = True
                elif is_new_candle:
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "strategy": str(ensemble.get("dominant_strategy", "")),
                            "action": "WAIT",
                            "reason": f"ensemble {ensemble.get('action', 'WAIT')} (no entry signal)",
                        }
                    )

            if pos is None and sig_side in ("long", "short") and entry_ok:
                if rotation_entry_set is not None:
                    _rsym = str(symbol).replace("/", "-")
                    if _rsym not in rotation_entry_set:
                        if is_new_candle:
                            log_step(
                                {
                                    "time": _now(),
                                    "symbol": symbol,
                                    "price": price,
                                    "scenario": scenario,
                                    "action": "BLOCK",
                                    "reason": "asset_rotation: symbol not in active rotation set",
                                }
                            )
                        continue
                if not bool(runtime_config.get("trading_enabled", True)):
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "action": "BLOCK",
                            "reason": "Auto-response paused trading",
                        }
                    )
                    continue
                if not bool(runtime_config.get("reentry_gating_enabled", False)):
                    on_cd, cd_remaining, cd_reason = cooldown_engine.is_on_cooldown(symbol)
                    if on_cd:
                        cooldown_snapshot = {
                            "active": True,
                            "remaining_sec": int(cd_remaining),
                            "reason": cd_reason,
                            "loss_streak": cooldown_engine.loss_streak,
                        }
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": price,
                                "scenario": scenario,
                                "action": "BLOCK",
                                "reason": f"Cooldown active: {cd_reason} ({int(cd_remaining)}s)",
                            }
                        )
                        continue
                if dd_mode == "STOP" and execution_mode != "SIM":
                    log_step({"time": _now(), "symbol": symbol, "price": price, "scenario": scenario, "action": "BLOCK", "reason": "Drawdown STOP"})
                    continue
                if not brain.approve_trade(
                    symbol, conf, positions, mode, max_positions, rotation_active=rotation_entry_set
                ):
                    log_step({"time": _now(), "symbol": symbol, "price": price, "scenario": scenario, "action": "BLOCK", "reason": "Brain approval failed"})
                    continue

                # 2. Correlation filter
                is_corr, corr_with, corr_value = correlation_engine.is_correlated(symbol, positions, threshold=0.8)
                if is_corr:
                    risk_warning = f"Skipped {symbol}: high correlation with {corr_with} ({corr_value:.2f})"
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "action": "BLOCK",
                            "reason": risk_warning,
                        }
                    )
                    continue

                strat = str(selected_for_signal or selected_strategy or ("TREND" if "TREND" in scenario else "MR")).upper()
                bias = news.asset_news_bias(symbol, articles)
                # Block trades if strong negative news
                if bias < -2:
                    log_step({"time": _now(), "symbol": symbol, "price": price, "scenario": scenario, "action": "BLOCK", "reason": "Negative news bias"})
                    continue
                # Boost/reduce confidence from asset-specific news, then blend with ensemble confidence.
                conf = conf * (1 + (bias * 0.05))
                conf = max(0.0, min(conf, 1.0))
                conf = max(0.0, min(1.0, (conf + ensemble_conf) / 2.0))
                conf *= float(structure_conf_mult)
                conf = max(0.0, min(1.0, conf))
                if bool(runtime_config.get("calibration_error_block_enabled", True)):
                    _cmax = float(runtime_config.get("calibration_error_max", 0.22))
                    _cmin_n = int(runtime_config.get("calibration_error_min_bucket_n", 12))
                    rej_cal, cal_gate = should_reject_for_calibration_error(
                        conf, _cmax, min_samples=_cmin_n
                    )
                    if rej_cal:
                        _cb_key = f"calibration_err:{symbol}:{cal_gate.get('bucket_index')}"
                        _tnow = time.time()
                        if (_tnow - float(last_confidence_block_ts.get(_cb_key, 0.0))) >= 120.0:
                            last_confidence_block_ts[_cb_key] = _tnow
                            log_step(
                                {
                                    "time": _now(),
                                    "symbol": symbol,
                                    "price": price,
                                    "scenario": scenario,
                                    "strategy": strat,
                                    "action": "BLOCK",
                                    "reason": (
                                        f"Calibration error {float(cal_gate.get('error', 0.0)):.2f} "
                                        f"> {_cmax:.2f} (raw={float(cal_gate.get('raw', conf)):.2f} "
                                        f"win_rate={cal_gate.get('bucket_win_rate')}, n={cal_gate.get('bucket_n')})"
                                    ),
                                }
                            )
                        continue
                rc_g = runtime_config
                _thr = float(rc_g.get("recovery_gate_conf_normal", 0.70))
                if float(volatility) >= float(rc_g.get("recovery_gate_volatility_high", 0.032)):
                    _thr = float(rc_g.get("recovery_gate_conf_high_vol", 0.80))
                elif float(stability_01_loop) >= float(rc_g.get("recovery_gate_stability_loose_above", 0.78)):
                    _thr = float(rc_g.get("recovery_gate_conf_stable", 0.60))

                if dd_mode == "STOP":
                    confidence_threshold = max(0.92, _thr)
                elif dd_mode == "CRITICAL":
                    confidence_threshold = max(0.9, _thr)
                elif dd_mode == "DEFENSIVE":
                    confidence_threshold = max(0.8, _thr)
                else:
                    confidence_threshold = _thr

                recovery_size_mult = 1.0
                if recovery_mode == "CAUTIOUS":
                    recovery_size_mult = 0.7
                    confidence_threshold += float(rc_g.get("recovery_gate_bump_cautious", 0.05))
                elif recovery_mode == "DEFENSIVE":
                    recovery_size_mult = 0.5
                    confidence_threshold += float(rc_g.get("recovery_gate_bump_defensive", 0.10))
                elif recovery_mode == "RECOVERY":
                    recovery_size_mult = 0.3
                    confidence_threshold += float(rc_g.get("recovery_gate_bump_recovery", 0.15))
                    confidence_threshold = max(
                        confidence_threshold,
                        float(rc_g.get("recovery_gate_conf_recovery_state_min", 0.78)),
                    )

                confidence_threshold = float(max(0.35, min(confidence_threshold, 0.97)))
                if conf < confidence_threshold:
                    _cb_key = f"recovery_conf:{symbol}"
                    _tnow = time.time()
                    if (_tnow - float(last_confidence_block_ts.get(_cb_key, 0.0))) >= 120.0:
                        last_confidence_block_ts[_cb_key] = _tnow
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": price,
                                "scenario": scenario,
                                "strategy": strat,
                                "action": "BLOCK",
                                "reason": f"Recovery gate ({recovery_mode}) confidence {conf:.2f} < {confidence_threshold:.2f}",
                            }
                        )
                    continue

                if sig_side == "long" and bool(runtime_config.get("entry_quality_enabled", True)):
                    _eq = float(entry_quality_snap.get("entry_quality_score", 0.0) or 0.0)
                    _pwin_gate = float(entry_quality_snap.get("p_win") or 0.5)
                    _tg_eff, _blend = final_trade_grade(_eq, conf, _pwin_gate)
                    if _tg_eff == "C":
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": price,
                                "scenario": scenario,
                                "strategy": strat,
                                "action": "BLOCK",
                                "reason": (
                                    f"Entry quality grade C (blend={_blend:.3f}, eq={_eq:.3f}, conf={conf:.3f}) "
                                    f"(bounce={float(entry_quality_snap.get('entry_quality_bounce', 0.0)):.2f} "
                                    f"regime={float(entry_quality_snap.get('entry_quality_regime', 0.0)):.2f} "
                                    f"vol={float(entry_quality_snap.get('entry_quality_volatility', 0.0)):.2f})"
                                ),
                            }
                        )
                        continue

                if sig_side == "long" and bool(runtime_config.get("drawdown_protection_block_entries", True)):
                    _prot_th = float(runtime_config.get("drawdown_protection_threshold", 0.20))
                    if float(drawdown) + 1e-12 >= _prot_th:
                        _allow_prot_sim = bool(
                            str(execution_mode).upper() == "SIM"
                            and bool(runtime_config.get("drawdown_protection_allow_sim", False))
                        )
                        if not _allow_prot_sim:
                            log_step(
                                {
                                    "time": _now(),
                                    "symbol": symbol,
                                    "price": price,
                                    "scenario": scenario,
                                    "strategy": strat,
                                    "action": "BLOCK",
                                    "reason": (
                                        f"PROTECTION mode: drawdown {float(drawdown):.2%} >= {_prot_th:.0%} "
                                        f"(exits only)"
                                    ),
                                }
                            )
                            continue

                if sig_side == "long" and bool(runtime_config.get("sizing_guardrails_enabled", True)):
                    if bool(runtime_config.get("sizing_block_new_below_stability", False)):
                        _st_blk = float(stability_01_loop)
                        if _st_blk < float(runtime_config.get("sizing_stability_block_threshold", 0.4)):
                            log_step(
                                {
                                    "time": _now(),
                                    "symbol": symbol,
                                    "price": price,
                                    "scenario": scenario,
                                    "strategy": strat,
                                    "action": "BLOCK",
                                    "reason": (
                                        f"System stability {_st_blk:.2f} < "
                                        f"{float(runtime_config.get('sizing_stability_block_threshold', 0.4)):.2f}"
                                    ),
                                }
                            )
                            continue

                # 3. Strategy gating
                if not is_strategy_allowed(strat, strategy_perf):
                    log_step({"time": _now(), "symbol": symbol, "price": price, "scenario": scenario, "strategy": strat, "action": "BLOCK", "reason": "Strategy gate blocked"})
                    continue

                if auto_enabled and not auto_adjuster.is_allowed(symbol, scenario, strat):
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "strategy": strat,
                            "action": "BLOCK",
                            "reason": "Auto-adjust disabled weak combo",
                        }
                    )
                    continue

                # 4. Brain sizing
                base_size = brain.size_position(
                    equity,
                    max_exposure,
                    conf,
                    positions,
                    capital_multiplier=float(strategy_capital_mult),
                )
                if base_size <= 0:
                    log_step({"time": _now(), "symbol": symbol, "price": price, "scenario": scenario, "strategy": strat, "action": "BLOCK", "reason": "Base size <= 0"})
                    continue

                memory_weight = memory.get_weight(symbol, strat, scenario)
                auto_weight = auto_adjuster.get_weight(symbol, scenario, strat) if auto_enabled else 1.0
                combined_weight = memory_weight * auto_weight
                size_usd = brain.adaptive_size(equity, base_size / max(equity, 1e-12), combined_weight)
                size_usd *= float(selected_weight)
                size_usd *= volatility_engine.get_adjustment(symbol)
                size_usd *= float(runtime_config.get("size_multiplier", 1.0))
                # Apply drawdown penalty
                if dd_mode == "DEFENSIVE":
                    size_usd *= 0.5
                elif dd_mode == "CRITICAL":
                    size_usd *= 0.25
                size_usd *= recovery_size_mult
                size_usd *= position_size_multiplier(mia_regime)
                _buf_pre_q = float(size_usd)
                if bool(runtime_config.get("sizing_guardrails_enabled", True)):
                    _mxb = float(equity) * float(runtime_config.get("sizing_max_base_trade_pct", 0.35))
                    _buf_pre_q = min(_buf_pre_q, _mxb)
                if market_sentiment == "RISK_OFF":
                    _buf_pre_q *= 0.7
                elif market_sentiment == "HIGH_RISK":
                    _buf_pre_q *= 0.4
                if (
                    bool(runtime_config.get("drawdown_stability_enabled", True))
                    and str(drawdown_sizing_mode_label) == "DEFENSIVE"
                ):
                    _buf_pre_q *= float(runtime_config.get("drawdown_defensive_size_mult", 0.65))
                _qm_apply = 1.0
                if sig_side == "long" and bool(runtime_config.get("entry_quality_enabled", True)):
                    _qm_apply = float(entry_quality_snap.get("quality_size_multiplier", 1.0) or 1.0)
                    _qm_apply = max(0.0, min(1.0, _qm_apply))
                _stab_sys = float(stability_01_loop)
                _stab_dd = float(drawdown_stability_smoothed) if bool(
                    runtime_config.get("drawdown_stability_enabled", True)
                ) else 1.0
                _stab_apply = _stab_sys * _stab_dd
                if bool(runtime_config.get("sizing_linear_stability_enabled", True)):
                    size_usd = float(_buf_pre_q) * _qm_apply * _stab_sys * _stab_dd
                else:
                    size_usd = float(_buf_pre_q) * _qm_apply * _stab_dd
                size_usd_pre_quality = float(_buf_pre_q)
                if sig_side == "long" and bool(runtime_config.get("entry_quality_enabled", True)):
                    entry_quality_snap["stability_size_multiplier"] = float(_stab_apply)
                    entry_quality_snap["system_stability_multiplier"] = float(_stab_sys)
                    entry_quality_snap["drawdown_stability_multiplier"] = float(_stab_dd)
                    entry_quality_snap["quality_sizing_note"] = merge_sizing_notes(
                        str(entry_quality_snap.get("quality_sizing_note") or ""),
                        stability_sizing_note(_stab_sys),
                        drawdown_sizing_note(float(drawdown), float(drawdown_stability_smoothed)),
                    )
                    latest_ensemble_by_symbol[symbol]["entry_quality"] = entry_quality_snap
                remaining = max_exposure - sum(
                    float(p.get("remaining_size_usd", p.get("size_usd", 0.0)) or 0.0) for p in positions.values()
                )
                size_usd = min(size_usd, max(0.0, remaining))
                if bool(runtime_config.get("position_mgmt_enabled", True)):
                    size_usd = cap_size_usd_by_risk_long(
                        float(equity),
                        float(size_usd),
                        risk_pct=float(runtime_config.get("risk_per_trade_pct", 0.01)),
                        stop_distance_pct=float(runtime_config.get("stop_loss_pct", 0.02)),
                    )
                pre_stability = size_usd
                if bool(runtime_config.get("sizing_linear_stability_enabled", True)):
                    pass
                else:
                    size_usd = adjust_risk_usd(size_usd)
                if size_usd <= 0 and pre_stability > 0:
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "strategy": strat,
                            "action": "BLOCK",
                            "reason": "System stability HALT — risk sizing zeroed",
                        }
                    )
                    continue
                if size_usd <= 0:
                    log_step({"time": _now(), "symbol": symbol, "price": price, "scenario": scenario, "strategy": strat, "action": "BLOCK", "reason": "No remaining exposure"})
                    continue
                if (
                    sig_side == "long"
                    and bool(runtime_config.get("sizing_guardrails_enabled", True))
                    and float(size_usd) > 0
                ):
                    if execution_mode == "SIM":
                        _mnt = float(runtime_config.get("sizing_min_trade_usd_sim", 10.0))
                    else:
                        _mnt = float(equity) * float(runtime_config.get("sizing_min_trade_pct", 0.12))
                    if float(size_usd) + 1e-9 < _mnt:
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": price,
                                "scenario": scenario,
                                "strategy": strat,
                                "action": "BLOCK",
                                "reason": (
                                    f"Below min trade size ({float(size_usd):.2f} < {_mnt:.2f} USD, "
                                    f"{_mnt / max(float(equity), 1e-12):.1%} of equity)"
                                ),
                            }
                        )
                        continue
                if execution_mode == "LIVE" and not live_on:
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "strategy": strat,
                            "action": "BLOCK",
                            "reason": "Live session stopped (use Home Start)",
                        }
                    )
                    continue
                if execution_mode in ("SIM", "SANDBOX") and not sim_on:
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": price,
                            "scenario": scenario,
                            "strategy": strat,
                            "action": "BLOCK",
                            "reason": "Simulation stopped (use Simulation Start)",
                        }
                    )
                    continue
                if execution_mode == "LIVE":
                    if execution_daily_count >= max_live_daily_trades:
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": price,
                                "scenario": scenario,
                                "strategy": strat,
                                "action": "BLOCK",
                                "reason": f"LIVE daily trade cap reached ({max_live_daily_trades})",
                            }
                        )
                        continue
                    if size_usd > max_live_trade_size:
                        size_usd = max_live_trade_size
                order_type = execution_engine.choose_order_type(volatility)
                side_name = "buy" if sig_side == "long" else "sell"
                adjusted_price, effective_slippage = execution_engine.adjust_price(price, side_name, order_type)
                execution_engine.simulate_latency()
                fill_ratio = execution_engine.fill_ratio(order_type)
                if fill_ratio < 1.0:
                    size_usd *= fill_ratio
                execution_snapshot = {
                    "mode": order_type.upper(),
                    "slippage_bps": round(effective_slippage * 10000.0, 2),
                    "fill_ratio": round(fill_ratio, 4),
                    "note": f"Filled at {adjusted_price:.2f} (adjusted execution)",
                }
                _buf_usd = float(runtime_config.get("capital_min_buffer_usd", 0.0))
                _csm_flag = bool(runtime_config.get("capital_safe_mode", False))
                _cap_snap_pre = capital_snapshot(equity, gain_pot, positions, price_data)
                _fee_rt = float(getattr(execution, "fee_rate", 0.001))
                _afford_cap, _afford_clamped = clamp_notional_to_spendable(
                    size_usd,
                    available_balance=float(_cap_snap_pre["available_balance"]),
                    fee_rate=_fee_rt,
                    min_buffer=_buf_usd,
                )
                if _afford_clamped:
                    size_usd = _afford_cap
                    if sig_side == "long" and bool(runtime_config.get("entry_quality_enabled", True)):
                        _notes = str(entry_quality_snap.get("quality_sizing_note") or "")
                        _cap_msg = "Reduced size to fit available balance"
                        entry_quality_snap["quality_sizing_note"] = (
                            f"{_notes}; {_cap_msg}" if _notes else _cap_msg
                        )
                        latest_ensemble_by_symbol[symbol]["entry_quality"] = entry_quality_snap
                if sig_side == "long" and bool(runtime_config.get("entry_quality_enabled", True)):
                    _eq_pct_pf = round(float(size_usd) / max(float(equity), 1e-12) * 100.0, 2)
                    entry_quality_snap["position_size_pct_portfolio"] = _eq_pct_pf
                    entry_quality_snap["position_size_pre_quality_pct_portfolio"] = round(
                        float(size_usd_pre_quality) / max(float(equity), 1e-12) * 100.0, 2
                    )
                    _tg = str(entry_quality_snap.get("trade_grade") or "?")
                    _pqpct = float(entry_quality_snap.get("entry_quality_pct") or 0.0)
                    entry_quality_snap["trade_display_line"] = f"Trade: {_tg} ({_pqpct:.0f}%)"
                    entry_quality_snap["position_sizing_display_line"] = (
                        f"Position Size: {_eq_pct_pf:.0f}% of portfolio"
                    )
                    _eff_stab = float(entry_quality_snap.get("stability_size_multiplier", 1.0) or 1.0)
                    entry_quality_snap["sizing_summary_line"] = (
                        f"Drawdown: {float(drawdown) * 100.0:.1f}% | Mode: {drawdown_sizing_mode_label} | "
                        f"DD-Stab: {float(entry_quality_snap.get('drawdown_stability_multiplier', 1.0) or 1.0):.2f} | "
                        f"Quality: {float(entry_quality_snap.get('entry_quality_pct', 0.0) or 0.0):.0f}% "
                        f"({entry_quality_snap.get('trade_grade', '?')}) | "
                        f"Sys-Stab: {float(stability_01_loop) * 100.0:.0f}% | "
                        f"Eff-Stab: {_eff_stab:.2f} | "
                        f"Position Size: {_eq_pct_pf:.0f}%"
                    )
                    _ps = build_sizing_ui_snapshot(
                        entry_quality_snap=entry_quality_snap,
                        stability_01=float(stability_01_loop),
                        equity=float(equity),
                        size_usd=float(size_usd),
                        quality_mult=float(entry_quality_snap.get("quality_size_multiplier", 1.0) or 1.0),
                    )
                    _ps["drawdown_pct"] = float(drawdown_stability_snapshot["drawdown_pct"])
                    _ps["drawdown_mode"] = str(drawdown_sizing_mode_label)
                    _ps["drawdown_stability_smoothed"] = float(drawdown_stability_smoothed)
                    _ps["effective_stability_multiplier"] = _eff_stab
                    entry_quality_snap["position_sizing"] = _ps
                    latest_ensemble_by_symbol[symbol]["entry_quality"] = entry_quality_snap
                _fee_pre = execution.apply_fees(size_usd)
                _cost_pre = float(size_usd) + float(_fee_pre)
                _pre_ok, _pre_reason = can_execute_buy(
                    _cost_pre,
                    _cap_snap_pre["available_balance"],
                    min_buffer=_buf_usd,
                    capital_safe_mode=_csm_flag,
                )
                if not _pre_ok:
                    log_event(
                        f"[BLOCKED] BUY — insufficient funds ({_pre_reason} cost={_cost_pre:.2f} "
                        f"avail={_cap_snap_pre['available_balance']:.2f} locked={_cap_snap_pre['locked_capital']:.2f})",
                        "WARNING",
                    )
                    log_step(
                        {
                            "time": _now(),
                            "symbol": symbol,
                            "price": adjusted_price,
                            "scenario": scenario,
                            "strategy": strat,
                            "action": "BLOCK",
                            "reason": f"capital_guard:{_pre_reason}",
                        }
                    )
                    continue
                if execution_mode == "SIM":
                    fill_price, entry_fee = execution.execute_entry(
                        adjusted_price,
                        sig_side,
                        size_usd,
                        volatility=volatility,
                        candle_volume_notional=candle_volume_notional,
                    )
                    sim_ex.prepare_fill(fill_price)
                    amt_oms = float(size_usd) / max(fill_price, 1e-12)
                    _cap_for_route = capital_snapshot(equity, gain_pot, positions, price_data)
                    _entry_ctx = {
                        "available_balance": _cap_for_route["available_balance"],
                        "fee_usd": float(entry_fee),
                        "min_buffer": _buf_usd,
                        "capital_safe_mode": _csm_flag,
                        "min_trade_quantity": float(runtime_config.get("min_trade_quantity", 0.0)),
                    }
                    routed_sim = router.execute(
                        symbol, side_name, amt_oms, fill_price, capital_context=_entry_ctx
                    )
                    if routed_sim.get("skipped"):
                        log_event(f"[BLOCKED] BUY — {routed_sim.get('reason')}: {routed_sim}", "WARNING")
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": fill_price,
                                "scenario": scenario,
                                "strategy": strat,
                                "action": "BLOCK",
                                "reason": f"capital_guard:{routed_sim.get('reason')}",
                            }
                        )
                        continue
                    if str(routed_sim.get("status", "")).lower() != "filled":
                        log_event(f"SIM ExecutionRouter.execute did not fill: {routed_sim}", "WARNING")
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": fill_price,
                                "scenario": scenario,
                                "strategy": strat,
                                "action": "BLOCK",
                                "reason": "execution not filled",
                            }
                        )
                        continue
                    log_event(
                        f"[EXECUTED] BUY — qty={float(routed_sim.get('size', 0.0)):.8f} "
                        f"notional≈{float(size_usd):.2f} USD ({symbol})",
                        "INFO",
                    )
                else:
                    amount = size_usd / max(adjusted_price, 1e-12)
                    if execution_mode == "SANDBOX" and router.exchange is sim_ex:
                        sim_ex.prepare_fill(float(adjusted_price))
                    _fee_live = execution.apply_fees(size_usd)
                    _cap_for_route = capital_snapshot(equity, gain_pot, positions, price_data)
                    _entry_ctx = {
                        "available_balance": _cap_for_route["available_balance"],
                        "fee_usd": float(_fee_live),
                        "min_buffer": _buf_usd,
                        "capital_safe_mode": _csm_flag,
                        "min_trade_quantity": float(runtime_config.get("min_trade_quantity", 0.0)),
                    }
                    routed = router.execute(
                        symbol, side_name, amount, adjusted_price, capital_context=_entry_ctx
                    )
                    if routed.get("skipped"):
                        log_event(f"[BLOCKED] BUY — {routed.get('reason')}: {routed}", "WARNING")
                        log_step(
                            {
                                "time": _now(),
                                "symbol": symbol,
                                "price": adjusted_price,
                                "scenario": scenario,
                                "strategy": strat,
                                "action": "BLOCK",
                                "reason": f"capital_guard:{routed.get('reason')}",
                            }
                        )
                        continue
                    status = str(routed.get("status", "")).lower()
                    if execution_mode == "LIVE":
                        if status != "filled":
                            reason = str(routed.get("reason") or "Order not filled")
                            failsafe_engine.log_error()
                            log_step(
                                {
                                    "time": _now(),
                                    "symbol": symbol,
                                    "price": adjusted_price,
                                    "scenario": scenario,
                                    "strategy": strat,
                                    "action": "BLOCK",
                                    "reason": f"LIVE execution failed: {reason}",
                                }
                            )
                            continue
                        order_obj = routed.get("order", {}) if isinstance(routed.get("order"), dict) else {}
                        fill_price = float(order_obj.get("filled_price") or order_obj.get("average") or adjusted_price)
                        execution_daily_count += 1
                    else:
                        fill_price = adjusted_price
                    entry_fee = float(_fee_live)
                    log_event(
                        f"[EXECUTED] BUY — qty={float(routed.get('size', 0.0)):.8f} "
                        f"notional≈{float(size_usd):.2f} USD ({symbol})",
                        "INFO",
                    )
                _fp_open = float(fill_price)
                _mgmt_on = bool(runtime_config.get("position_mgmt_enabled", True))
                _grade_for_tpsl = (
                    str(entry_quality_snap.get("trade_grade") or "").strip()
                    if sig_side == "long" and bool(runtime_config.get("entry_quality_enabled", True))
                    else ""
                )
                _tp_ad, _sl_ad = resolve_adaptive_tpsl_for_entry(
                    runtime_config,
                    trade_grade=_grade_for_tpsl or None,
                    market_regime=str(mia_regime),
                )
                _sl_pct = float(runtime_config.get("stop_loss_pct", 0.02))
                if strategy_mode == "SCALP":
                    _sl_pct = min(_sl_pct, 0.015)
                _tp_pct = float(runtime_config.get("take_profit_pct", 0.0) or 0.0)
                if _sl_ad is not None:
                    _sl_pct = float(_sl_ad)
                if strategy_mode == "SCALP":
                    _sl_pct = min(_sl_pct, 0.015)
                if _tp_ad is not None:
                    _tp_pct = float(_tp_ad)
                _is_long = str(sig_side) == "long"
                if execution_mode == "SIM":
                    _fq = float(routed_sim.get("size")) if routed_sim.get("size") is not None else float(amt_oms)
                else:
                    _fq = float(routed.get("size")) if routed.get("size") is not None else float(amount)
                _filled_notional = _fq * _fp_open
                entry_fee = execution.apply_fees(_filled_notional)
                _inv_open = round2(_filled_notional + float(entry_fee))
                positions[symbol] = {
                    "timestamp": _now(),
                    "symbol": symbol,
                    "scenario": scenario,
                    "strategy": strat,
                    "side": sig_side,
                    "entry": fill_price,
                    "entry_price": float(fill_price),
                    "quantity": float(_fq),
                    "size_usd": _inv_open,
                    "remaining_size_usd": float(_inv_open),
                    "initial_size_usd": float(_inv_open),
                    "invested_amount": float(_inv_open),
                    "entry_fee": entry_fee,
                    "entry_fee_remaining": float(entry_fee),
                    "position_id": new_position_id(),
                    "confidence": conf,
                    "weight": combined_weight,
                    "auto_weight": auto_weight,
                    "ensemble_action": str(ensemble.get("action", "WAIT")),
                    "strategy_mode": str(strategy_mode),
                    "entry_features": extract_features(df),
                    "stop_loss": initial_stop_loss_long(_fp_open, _sl_pct) if _mgmt_on and _is_long else None,
                    "take_profit": initial_take_profit_long(_fp_open, _tp_pct) if _mgmt_on and _is_long and _tp_pct > 0 else None,
                    "trailing_stop": None,
                    "highest_price": round2(_fp_open) if _mgmt_on and _is_long else None,
                    "excursion_high": round2(_fp_open),
                    "excursion_low": round2(_fp_open),
                    "opened_at_unix": time.time(),
                    "min_unrealized_pnl_usd": 0.0,
                    "registry_strategy": (str(dyn_meta.get("strategy")) if dyn_meta.get("dynamic") else None),
                    "entry_mia_regime": str(mia_regime),
                }
                if _is_long and bool(runtime_config.get("entry_quality_enabled", True)):
                    positions[symbol]["entry_quality_score"] = float(
                        entry_quality_snap.get("entry_quality_score", 0.0) or 0.0
                    )
                    positions[symbol]["trade_grade"] = str(entry_quality_snap.get("trade_grade") or "")
                    positions[symbol]["quality_size_multiplier"] = float(
                        entry_quality_snap.get("quality_size_multiplier", 1.0) or 1.0
                    )
                    positions[symbol]["entry_notional_pre_quality_usd"] = float(size_usd_pre_quality)
                    positions[symbol]["entry_notional_ordered_usd"] = float(size_usd)
                    positions[symbol]["system_stability_at_entry"] = float(stability_01_loop)
                    positions[symbol]["drawdown_at_entry"] = float(drawdown)
                    positions[symbol]["drawdown_stability_at_entry"] = float(drawdown_stability_smoothed)
                    _eqlog = list(runtime_config.get("entry_quality_sizing_log") or [])
                    _eqlog.append(
                        {
                            "time": _now(),
                            "symbol": str(symbol),
                            "entry_quality_score": float(entry_quality_snap.get("entry_quality_score", 0.0) or 0.0),
                            "trade_grade": str(entry_quality_snap.get("trade_grade") or ""),
                            "quality_size_multiplier": float(
                                entry_quality_snap.get("quality_size_multiplier", 1.0) or 1.0
                            ),
                            "notional_pre_quality_usd": float(size_usd_pre_quality),
                            "notional_ordered_usd": float(size_usd),
                            "filled_invested_usd": float(_inv_open),
                            "system_stability_score": float(stability_01_loop),
                            "drawdown_at_entry": float(drawdown),
                            "drawdown_stability_at_entry": float(drawdown_stability_smoothed),
                        }
                    )
                    _lmx = int(runtime_config.get("entry_quality_sizing_log_max", 500))
                    runtime_config["entry_quality_sizing_log"] = _eqlog[-_lmx:]
                if bool(runtime_config.get("reentry_gating_enabled", True)) and _is_long:
                    reset_after_buy(reentry_states, symbol)
                note_strategy_entry_executed(symbol, _dynamic_strategy_locks)
                log_step(
                    {
                        "time": _now(),
                        "symbol": symbol,
                        "price": fill_price,
                        "scenario": scenario,
                        "strategy": strat,
                        "confidence": round(conf, 3),
                        "action": "BUY" if sig_side == "long" else "SELL",
                        "reason": f"{scenario} + confidence {conf:.2f}",
                        "size": round(float(size_usd), 4),
                        "allocation": round(float(selected_weight), 4),
                    }
                )
                if execution_mode in ("SIM", "SANDBOX"):
                    _fp = float(fill_price)
                    _units = float(size_usd) / max(_fp, 1e-12)
                    insert_sim_audit_trade(
                        {
                            "timestamp": _now(),
                            "symbol": symbol,
                            "action": "BUY" if sig_side == "long" else "SELL",
                            "size": _units,
                            "price": _fp,
                            "value": float(size_usd),
                            "pnl": 0.0,
                            "entry_value": 0.0,
                            "scenario": scenario,
                            "strategy": strat,
                        }
                    )
                continue

            if pos is not None:
                entry = float(pos["entry"])
                side = str(pos["side"])
                rem = remaining_size_usd(pos)
                if rem <= 0:
                    positions.pop(symbol, None)
                    continue
                entry_fee_total = float(pos.get("entry_fee", 0.0))
                entry_fee_rem = float(pos.get("entry_fee_remaining", entry_fee_total))
                mgmt = bool(runtime_config.get("position_mgmt_enabled", True))
                trail_pct = float(runtime_config.get("trailing_stop_pct", 0.02))
                part_frac = partial_close_fraction(float(runtime_config.get("partial_exit_fraction", 1.0)))

                if execution_mode == "LIVE" and not live_on:
                    continue
                if execution_mode != "LIVE" and not sim_on:
                    continue

                units = rem / max(entry, 1e-12)
                if side == "long":
                    ur_usd = (float(price) - entry) * units
                else:
                    ur_usd = (entry - float(price)) * units
                pos["min_unrealized_pnl_usd"] = min(float(pos.get("min_unrealized_pnl_usd", ur_usd)), ur_usd)
                pos = update_price_excursion(pos, float(price))
                positions[symbol] = pos

                risk_reason = None
                if mgmt and side == "long":
                    pos = update_trailing_stop_long(pos, float(price), trail_pct)
                    positions[symbol] = pos
                    risk_reason = exit_reason_long(
                        float(price),
                        stop_loss=pos.get("stop_loss"),
                        take_profit=pos.get("take_profit"),
                        trailing_stop=pos.get("trailing_stop"),
                    )
                elif mgmt and side == "short":
                    # Long-first stops/trailing; shorts still use strategy exits below
                    risk_reason = None

                ret = (price - entry) / entry if side == "long" else (entry - price) / entry
                pos_strategy_signal = selector.select_by_name(pos.get("strategy", "TREND"), df)
                pos_sig_side = pos_strategy_signal.side if pos_strategy_signal else None
                # Paper: a scalp target below round-trip costs books a "win" that loses money.
                _tp_scalp = 0.004 + (execution.round_trip_cost() if execution_mode == "SIM" else 0.0)
                strategy_exit = (ret >= _tp_scalp) or (ret <= -0.003) or (pos_sig_side and pos_sig_side != side)

                # ML exit timing: after hard stops / trailing (risk_reason), before signal-only exits.
                # Optional: tabular Q, DQN (rl_exit_backend), or logistic — never overrides risk_reason.
                ml_exit_full = False
                ml_exit_partial = False
                if bool(runtime_config.get("ml_exit_enabled", True)) and side == "long":
                    ml_hi = float(runtime_config.get("ml_exit_confidence_high", 0.7))
                    ml_lo = float(runtime_config.get("ml_exit_confidence_low", 0.3))
                    ml_feats = build_exit_feature_vector(
                        pos,
                        df,
                        float(price),
                        strategy_side=pos_sig_side,
                        position_side=side,
                    )
                    pos["ml_exit_features_vec"] = ml_feats
                    pos["last_regime"] = market_regime
                    use_rl = bool(runtime_config.get("rl_exit_enabled", False)) and bool(
                        runtime_config.get("rl_master_enabled", False)
                    )
                    stability = execution_stability(list(runtime_config.get("rl_recent_returns") or []))
                    execute_rl = rl_exit_may_execute(
                        runtime_config,
                        portfolio_drawdown=float(drawdown),
                        stability=stability,
                    )
                    rl_backend = str(runtime_config.get("rl_exit_backend", "table")).lower()
                    exposure_sum = sum(
                        float(p.get("remaining_size_usd", p.get("size_usd", 0.0)) or 0.0)
                        for p in positions.values()
                    )
                    pv_snap = float(volatility_snapshot.get(symbol, {}).get("value", volatility))
                    trend15 = float(mtf_trend15_by_symbol.get(str(symbol), 0.0))
                    if use_rl:
                        rl_eps = float(runtime_config.get("rl_exit_epsilon", 0.1))
                        if rl_backend == "dqn":
                            pos.pop("rl_exit_state_key", None)
                            dqn_state = build_dqn_state_vector(
                                ml_feats,
                                pos,
                                trend_15m=trend15,
                                regime=str(market_regime),
                                portfolio_equity=float(equity),
                                portfolio_drawdown=float(drawdown),
                                exposure_usd=exposure_sum,
                                portfolio_vol=pv_snap,
                            )
                            pos["rl_dqn_state_vec"] = dqn_state
                            rl_act = choose_dqn_action(runtime_config, dqn_state, epsilon=rl_eps)
                            q_arr = predict_q_values(dqn_state, runtime_config)
                            q_top = float(q_arr.max())
                            if rl_act == "EXIT":
                                ml_pred = {"action": "EXIT", "confidence": 0.85, "score": 0.85}
                            elif rl_act == "PARTIAL_EXIT":
                                ml_pred = {"action": "PARTIAL_EXIT", "confidence": 0.55, "score": 0.5}
                            else:
                                ml_pred = {"action": "HOLD", "confidence": 0.6, "score": 0.4}
                            pos["ml_exit"] = {
                                "action": ml_pred["action"],
                                "confidence": round(float(ml_pred["confidence"]), 4),
                                "score": round(float(q_top), 4),
                                "source": "dqn",
                                "regime": str(market_regime),
                            }
                        else:
                            pos.pop("rl_dqn_state_vec", None)
                            sk = build_rl_state_key_from_position(
                                pos, ml_feats, rem_usd=rem, entry=float(entry)
                            )
                            pos["rl_exit_state_key"] = sk
                            rl_act = choose_rl_action(runtime_config, sk, epsilon=rl_eps)
                            if rl_act == "EXIT":
                                ml_pred = {"action": "EXIT", "confidence": 0.85, "score": 0.85}
                            elif rl_act == "PARTIAL_EXIT":
                                ml_pred = {"action": "PARTIAL_EXIT", "confidence": 0.55, "score": 0.5}
                            else:
                                ml_pred = {"action": "HOLD", "confidence": 0.6, "score": 0.4}
                            pos["ml_exit"] = {
                                "action": ml_pred["action"],
                                "confidence": round(float(ml_pred["confidence"]), 4),
                                "score": round(float(ml_pred["score"]), 4),
                                "source": "q_rl",
                                "rl_state": sk,
                                "regime": str(market_regime),
                            }
                    else:
                        pos.pop("rl_exit_state_key", None)
                        pos.pop("rl_dqn_state_vec", None)
                        ml_pred = predict_exit_from_features(ml_feats, runtime_config, high=ml_hi, low=ml_lo)
                        pos["ml_exit"] = {
                            "action": ml_pred["action"],
                            "confidence": round(float(ml_pred["confidence"]), 4),
                            "score": round(float(ml_pred["score"]), 4),
                            "source": "logistic",
                            "regime": str(market_regime),
                            "strategy_mode": str(strategy_mode),
                            "execute_rl": False,
                            "stability": round(float(stability), 4),
                        }
                    positions[symbol] = pos
                    if use_rl:
                        pos["ml_exit"] = dict(pos.get("ml_exit") or {})
                        pos["ml_exit"]["execute_rl"] = bool(execute_rl)
                        pos["ml_exit"]["stability"] = round(float(stability), 4)
                        pos["ml_exit"]["strategy_mode"] = str(strategy_mode)
                        positions[symbol] = pos
                    if not risk_reason:
                        if use_rl:
                            rl_act_exec = rl_act if execute_rl else "HOLD"
                            if rl_act_exec == "EXIT":
                                ml_exit_full = True
                            elif rl_act_exec == "PARTIAL_EXIT":
                                ml_exit_partial = True
                        else:
                            if ml_pred["action"] == "EXIT" and float(ml_pred["confidence"]) >= ml_hi:
                                ml_exit_full = True
                            elif ml_pred["action"] == "PARTIAL_EXIT":
                                ml_exit_partial = True
                else:
                    pos.pop("ml_exit", None)
                    pos.pop("ml_exit_features_vec", None)
                    pos.pop("rl_exit_state_key", None)
                    pos.pop("rl_dqn_state_vec", None)
                    positions[symbol] = pos

                want_exit = bool(risk_reason) or ml_exit_full or ml_exit_partial or strategy_exit
                if not want_exit:
                    continue

                if risk_reason or ml_exit_full:
                    exit_frac = 1.0
                elif ml_exit_partial:
                    exit_frac = float(runtime_config.get("ml_exit_partial_fraction", 0.5))
                elif strategy_exit:
                    exit_frac = part_frac
                else:
                    exit_frac = 0.0
                if risk_reason:
                    exit_reason_tag = str(risk_reason)
                elif ml_exit_full:
                    exit_reason_tag = "ml_exit"
                elif ml_exit_partial:
                    exit_reason_tag = "ml_partial"
                elif strategy_exit:
                    exit_reason_tag = "strategy"
                else:
                    exit_reason_tag = ""

                closed_usd = round2(rem * exit_frac)
                closed_usd = max(0.0, min(closed_usd, rem))
                if closed_usd <= 0:
                    continue

                entry_fee_slice = round2(entry_fee_rem * (closed_usd / max(rem, 1e-12)))

                _cap_exit = capital_snapshot(equity, gain_pot, positions, price_data)
                _exit_fee_est = execution.apply_fees(closed_usd)
                _pos_qty_close = float(pos.get("quantity") or (rem / max(float(entry), 1e-12)))
                _exit_ctx = {
                    "available_balance": _cap_exit["available_balance"],
                    "has_open_position": True,
                    "max_sell_quantity": _pos_qty_close,
                    "fee_usd": 0.0,
                    "min_buffer": float(runtime_config.get("capital_min_buffer_usd", 0.0)),
                    "capital_safe_mode": bool(runtime_config.get("capital_safe_mode", False)),
                    "min_trade_quantity": float(runtime_config.get("min_trade_quantity", 0.0)),
                }
                if execution_mode == "LIVE":
                    amount = closed_usd / max(entry, 1e-12)
                    side_exit = "sell" if side == "long" else "buy"
                    _exit_ctx_live = dict(_exit_ctx)
                    if side_exit == "buy":
                        _exit_ctx_live["fee_usd"] = float(_exit_fee_est)
                    routed_exit = router.execute(
                        symbol, side_exit, amount, price, capital_context=_exit_ctx_live
                    )
                    if routed_exit.get("skipped"):
                        log_event(f"[BLOCKED] SELL — {routed_exit.get('reason')}: {routed_exit}", "WARNING")
                        continue
                    status = str(routed_exit.get("status", "")).lower()
                    if status != "filled":
                        failsafe_engine.log_error()
                        continue
                    order_obj = routed_exit.get("order", {}) if isinstance(routed_exit.get("order"), dict) else {}
                    fill_price = float(order_obj.get("filled_price") or order_obj.get("average") or price)
                    exit_fee = 0.0
                else:
                    exit_side = "short" if side == "long" else "long"
                    fill_price, exit_fee = execution.execute_exit(
                        price,
                        exit_side,
                        closed_usd,
                        volatility=volatility,
                        candle_volume_notional=candle_volume_notional,
                    )
                    exit_leg = "sell" if side == "long" else "buy"
                    if execution_mode == "SIM" or (execution_mode == "SANDBOX" and router.exchange is sim_ex):
                        sim_ex.prepare_fill(fill_price)
                        amt_x = float(closed_usd) / max(fill_price, 1e-12)
                        _exit_fee_ctx = dict(_exit_ctx)
                        _exit_fee_ctx["fee_usd"] = float(exit_fee)
                        if exit_leg == "buy":
                            routed_x = router.execute(
                                symbol, exit_leg, amt_x, fill_price, capital_context=_exit_fee_ctx
                            )
                        else:
                            routed_x = router.execute(
                                symbol, exit_leg, amt_x, fill_price, capital_context=_exit_ctx
                            )
                        if routed_x.get("skipped"):
                            log_event(f"[BLOCKED] EXIT — {routed_x.get('reason')}: {routed_x}", "WARNING")
                            continue
                        if str(routed_x.get("status", "")).lower() != "filled" and str(
                            routed_x.get("status", "")
                        ).lower() not in ("paper_trade",):
                            log_event(f"EXIT ExecutionRouter did not fill: {routed_x}", "WARNING")
                            continue

                gross_pnl, pnl = compute_long_exit_pnls(
                    entry=entry,
                    exit_price=float(fill_price),
                    size_usd_closed=closed_usd,
                    entry_fee_slice=entry_fee_slice,
                    exit_fee=float(exit_fee),
                    side=side,
                )
                log_event(
                    f"[EXECUTED] SELL/EXIT — {float(closed_usd):.2f} USD @ {float(fill_price):.4f} "
                    f"gross_pnl={float(gross_pnl):.4f} net_pnl={float(pnl):.4f} ({symbol})",
                    "INFO",
                )

                _full_position_close = (rem - closed_usd) <= 1e-6
                if _full_position_close:
                    _exc = excursion_metrics_at_close(pos=pos, exit_price=float(fill_price), side=side)
                    _opened_u = float(pos.get("opened_at_unix") or time.time())
                    _dur_sec = max(0.0, time.time() - _opened_u)
                else:
                    _exc = {
                        "max_price_after_entry": None,
                        "min_price_after_entry": None,
                        "mfe_pct": None,
                        "mae_pct": None,
                    }
                    _dur_sec = None
                _tg_close = str(pos.get("trade_grade") or "").strip() or None
                _mr_close = str(pos.get("entry_mia_regime") or pos.get("scenario") or "")

                _feat_base = {
                    **(dict(pos.get("entry_features")) if isinstance(pos.get("entry_features"), dict) else {}),
                    "exit_reason": exit_reason_tag,
                    "closed_notional_usd": closed_usd,
                    "min_unrealized_pnl_usd": float(pos.get("min_unrealized_pnl_usd", 0.0)),
                    "full_position_close": _full_position_close,
                }
                if _full_position_close and _exc.get("mfe_pct") is not None:
                    _feat_base["mfe_pct"] = _exc["mfe_pct"]
                    _feat_base["mae_pct"] = _exc["mae_pct"]
                    _feat_base["duration_sec"] = _dur_sec

                trade = {
                    "timestamp": pos["timestamp"],
                    "symbol": symbol,
                    "scenario": pos["scenario"],
                    "strategy": pos["strategy"],
                    "side": side,
                    "entry": entry,
                    "exit": fill_price,
                    "gross_pnl": gross_pnl,
                    "fees": entry_fee_slice + exit_fee,
                    "pnl": pnl,
                    "max_price_after_entry": _exc["max_price_after_entry"],
                    "min_price_after_entry": _exc["min_price_after_entry"],
                    "mfe_pct": _exc["mfe_pct"],
                    "mae_pct": _exc["mae_pct"],
                    "duration_sec": _dur_sec,
                    "trade_grade": _tg_close,
                    "market_regime": _mr_close or None,
                    "execution_mode": str(execution_mode).upper(),
                    "features_json": json.dumps(
                        {
                            **_feat_base,
                            "predicted_confidence": float(pos.get("confidence", 0.0) or 0.0),
                            **(
                                {
                                    "entry_quality_score": float(pos.get("entry_quality_score", 0.0) or 0.0),
                                    "trade_grade": str(pos.get("trade_grade") or ""),
                                    "quality_size_multiplier": float(pos.get("quality_size_multiplier", 0.0) or 0.0),
                                    "entry_notional_pre_quality_usd": float(
                                        pos.get("entry_notional_pre_quality_usd", 0.0) or 0.0
                                    ),
                                    "entry_notional_ordered_usd": float(
                                        pos.get("entry_notional_ordered_usd", 0.0) or 0.0
                                    ),
                                    "system_stability_at_entry": float(
                                        pos.get("system_stability_at_entry", 0.0) or 0.0
                                    ),
                                    "drawdown_at_entry": float(pos.get("drawdown_at_entry", 0.0) or 0.0),
                                    "drawdown_stability_at_entry": float(
                                        pos.get("drawdown_stability_at_entry", 0.0) or 0.0
                                    ),
                                    "pnl_at_exit": float(pnl),
                                }
                                if "entry_quality_score" in pos
                                else {}
                            ),
                        }
                    ),
                }
                if side == "long" and "entry_quality_score" in pos:
                    _eol = list(runtime_config.get("entry_quality_outcomes_log") or [])
                    _eol.append(
                        {
                            "time": _now(),
                            "symbol": str(symbol),
                            "entry_quality_score": float(pos.get("entry_quality_score", 0.0) or 0.0),
                            "trade_grade": str(pos.get("trade_grade") or ""),
                            "quality_size_multiplier": float(pos.get("quality_size_multiplier", 0.0) or 0.0),
                            "entry_notional_pre_quality_usd": float(
                                pos.get("entry_notional_pre_quality_usd", 0.0) or 0.0
                            ),
                            "entry_notional_ordered_usd": float(pos.get("entry_notional_ordered_usd", 0.0) or 0.0),
                            "closed_notional_usd": float(closed_usd),
                            "pnl": float(pnl),
                            "system_stability_at_entry": float(
                                pos.get("system_stability_at_entry", 0.0) or 0.0
                            ),
                            "drawdown_at_entry": float(pos.get("drawdown_at_entry", 0.0) or 0.0),
                            "drawdown_stability_at_entry": float(
                                pos.get("drawdown_stability_at_entry", 0.0) or 0.0
                            ),
                        }
                    )
                    _omx = int(runtime_config.get("entry_quality_outcomes_log_max", 500))
                    runtime_config["entry_quality_outcomes_log"] = _eol[-_omx:]
                if bool(runtime_config.get("ml_exit_online_learning", True)) and exit_reason_tag in (
                    "ml_exit",
                    "ml_partial",
                ):
                    _fe = pos.get("ml_exit_features_vec")
                    if isinstance(_fe, list) and len(_fe) == EXIT_FEATURE_DIM:
                        _lr = float(runtime_config.get("ml_exit_learning_rate", 0.05))
                        _min_ur = float(pos.get("min_unrealized_pnl_usd", 0.0))
                        _opened = float(pos.get("opened_at_unix") or time.time())
                        _hold_h = max(0.0, (time.time() - _opened) / 3600.0)
                        _align = float(_fe[8]) if len(_fe) > 8 else 0.0
                        _regime = str(pos.get("last_regime") or "TREND")
                        _recent_before = list(runtime_config.get("rl_recent_returns") or [])
                        if bool(runtime_config.get("reward_layered_enabled", True)):
                            _raw_r = compute_layered_exit_reward(
                                float(pnl),
                                _min_ur,
                                _regime,
                                portfolio_drawdown=float(drawdown),
                                portfolio_vol=float(volatility_snapshot.get(symbol, {}).get("value", volatility)),
                                recent_returns_before_this_trade=_recent_before,
                                holding_time_hours=_hold_h,
                                trend_alignment=_align,
                                trade_weight=float(runtime_config.get("reward_trade_weight", 0.6)),
                                sharpe_coef=float(runtime_config.get("reward_sharpe_coef", 2.0)),
                                time_coef=float(runtime_config.get("reward_time_coef", 0.01)),
                                alignment_coef=float(runtime_config.get("reward_alignment_coef", 2.0)),
                            )
                        else:
                            _raw_r = compute_exit_reward(
                                float(pnl),
                                _min_ur,
                                holding_time_hours=_hold_h,
                                trend_alignment=_align,
                                drawdown_coef=float(runtime_config.get("reward_drawdown_coef", 0.5)),
                                time_coef=float(runtime_config.get("reward_time_coef", 0.01)),
                                alignment_coef=float(runtime_config.get("reward_alignment_coef", 2.0)),
                            )
                        _scale = float(runtime_config.get("reward_normalize_scale", 10.0))
                        if bool(runtime_config.get("reward_shaping_enabled", True)):
                            _label = logistic_label_from_reward(_raw_r, scale=_scale)
                        else:
                            _label = 1.0 if float(pnl) > 0.0 else 0.0
                        runtime_config = apply_ml_exit_online_update(runtime_config, _fe, _label, lr=_lr)
                        _r_norm = normalize_reward(_raw_r, scale=_scale)
                        if bool(runtime_config.get("rl_exit_enabled", False)):
                            _rl_be = str(runtime_config.get("rl_exit_backend", "table")).lower()
                            _act_name = "EXIT" if exit_reason_tag == "ml_exit" else "PARTIAL_EXIT"
                            if _rl_be == "dqn":
                                _ds = pos.get("rl_dqn_state_vec")
                                if (
                                    isinstance(_ds, list)
                                    and len(_ds) == DQN_STATE_DIM
                                    and exit_reason_tag in ("ml_exit", "ml_partial")
                                ):
                                    _z = [0.0] * 16
                                    runtime_config = push_experience(
                                        runtime_config,
                                        _ds,
                                        _act_name,
                                        _r_norm,
                                        _z,
                                        True,
                                        max_buffer=int(runtime_config.get("dqn_buffer_max", 800)),
                                    )
                                    runtime_config = train_dqn_from_buffer(
                                        runtime_config,
                                        gamma=float(runtime_config.get("rl_exit_gamma", 0.9)),
                                        lr=float(runtime_config.get("dqn_learning_rate", 0.02)),
                                        max_steps=int(runtime_config.get("dqn_train_steps", 32)),
                                    )
                            else:
                                _sk = str(pos.get("rl_exit_state_key") or "")
                                if _sk and exit_reason_tag in ("ml_exit", "ml_partial"):
                                    runtime_config = update_q_terminal(
                                        runtime_config,
                                        _sk,
                                        _act_name,
                                        _r_norm,
                                        alpha=float(runtime_config.get("rl_exit_alpha", 0.1)),
                                        gamma=float(runtime_config.get("rl_exit_gamma", 0.9)),
                                        max_entries=int(runtime_config.get("rl_exit_max_q_entries", 3000)),
                                    )
                if execution_mode in ("SIM", "SANDBOX"):
                    _fp = float(fill_price)
                    _units = float(closed_usd) / max(_fp, 1e-12)
                    _exit_val = _fp * _units
                    insert_sim_audit_trade(
                        {
                            "timestamp": _now(),
                            "symbol": symbol,
                            "action": "SELL" if side == "long" else "BUY",
                            "size": _units,
                            "price": _fp,
                            "value": _exit_val,
                            "pnl": float(pnl),
                            "entry_value": float(closed_usd),
                            "scenario": pos.get("scenario"),
                            "strategy": pos.get("strategy"),
                        }
                    )
                insert_sim_trade(trade)
                try:
                    runtime_config = run_agent_learning_closed_trade(
                        trade,
                        mode=str(execution_mode).upper(),
                        full_close=bool(_full_position_close),
                        runtime_config=runtime_config,
                    )
                except Exception as _learn_exc:
                    log_event(f"agent_learning hook: {_learn_exc}", "WARNING")
                _reg_st = pos.get("registry_strategy")
                if _reg_st:
                    try:
                        dynamic_strategy_record_trade(
                            str(_reg_st),
                            str(pos.get("entry_mia_regime") or "TREND"),
                            float(pnl),
                        )
                    except Exception:
                        pass
                runtime_config = append_rl_trade_return(
                    runtime_config,
                    float(pnl),
                    max_len=int(runtime_config.get("rl_recent_returns_max", 50)),
                )
                runtime_config = merge_meta_into_runtime(runtime_config, load_sim_trades(limit=100))
                if _full_position_close:
                    runtime_config = on_trade_closed_update_adaptive_tpsl(
                        runtime_config,
                        load_sim_trades(limit=max(80, int(runtime_config.get("tpsl_adaptive_lookback", 250)))),
                    )
                    _max_vol_loop = max(
                        (
                            float(volatility_snapshot.get(str(sym), {}).get("value", 0.0) or 0.0)
                            for sym in symbols
                        ),
                        default=0.0,
                    )
                    runtime_config = on_trade_closed_bump_auto_config_counter(runtime_config)
                    runtime_config = maybe_run_auto_configuration(
                        runtime_config,
                        equity=float(equity),
                        drawdown=float(drawdown),
                        max_vol=float(_max_vol_loop),
                    )
                update_performance(
                    strategy=str(pos.get("strategy", "TREND")),
                    scenario=str(pos.get("scenario", scenario)),
                    pnl=float(pnl),
                    symbol=str(symbol),
                )
                ensemble_calibration_engine.record(action=str(pos.get("ensemble_action", "WAIT")), pnl=float(pnl))
                log_step(
                    {
                        "time": _now(),
                        "symbol": symbol,
                        "price": fill_price,
                        "scenario": pos["scenario"],
                        "strategy": pos["strategy"],
                        "action": "EXIT",
                        "reason": exit_reason_tag,
                        "pnl": round(float(pnl), 4),
                        "size": round(float(closed_usd), 4),
                    }
                )
                equity += pnl
                cooldown_engine.update_trade(symbol, pnl)
                cooldown_snapshot = {
                    "active": False,
                    "remaining_sec": 0,
                    "reason": "",
                    "loss_streak": cooldown_engine.loss_streak,
                }
                new_rem = round2(rem - closed_usd)
                new_entry_fee_rem = round2(entry_fee_rem - entry_fee_slice)
                _frac_close = float(closed_usd) / max(float(rem), 1e-12)
                _old_qty = float(pos.get("quantity") or (float(rem) / max(float(entry), 1e-12)))
                _new_qty = max(0.0, _old_qty * (1.0 - _frac_close))
                if new_rem <= 1e-6:
                    positions.pop(symbol, None)
                    if side == "long" and bool(runtime_config.get("reentry_gating_enabled", True)):
                        mark_wait_after_sell(reentry_states, symbol, float(fill_price))
                else:
                    pos["remaining_size_usd"] = new_rem
                    pos["size_usd"] = new_rem
                    pos["invested_amount"] = new_rem
                    pos["quantity"] = _new_qty
                    pos["entry_fee_remaining"] = max(0.0, new_entry_fee_rem)
                    positions[symbol] = pos
                last_trade_ts = datetime.now(timezone.utc)

        runtime_config["sim_open_positions_snapshot"] = _build_open_positions_snapshot(positions, price_data)
        _cap_final = capital_snapshot(equity, gain_pot, positions, price_data)
        runtime_config["capital_snapshot"] = {k: round(float(v), 6) for k, v in _cap_final.items()}
        runtime_config["capital_safe_mode"] = bool(_cap_final["available_balance"] <= 0.0)

        total_exposure = (
            sum(
                float(pos_item.get("remaining_size_usd", pos_item.get("size_usd", 0.0)) or 0.0)
                for pos_item in positions.values()
            )
            if positions
            else 0.0
        )
        total_equity = float(equity + gain_pot)
        equity, gain_pot, triggered_levels, lock_events = profit_lock_engine.check_and_lock(
            total_equity=total_equity,
            current_equity=equity,
            gain_pot=gain_pot,
            triggered_levels=triggered_levels,
        )
        last_lock_amount = 0.0
        if lock_events:
            for event in lock_events:
                last_lock_amount = float(event["amount"])
                log_transaction("profit_lock", float(event["amount"]))
                log_step(
                    {
                        "time": _now(),
                        "action": "PROFIT_LOCK",
                        "reason": f"Locked at {event['threshold'] * 100:.0f}% milestone",
                        "amount": float(event["amount"]),
                    }
                )
                alerts.alert(
                    "INFO",
                    f"Profit lock triggered at {event['threshold'] * 100:.0f}%: secured {event['amount']:.2f}",
                )
        now_ts = datetime.now(timezone.utc)
        if (now_ts - last_trade_ts).total_seconds() > 3600:
            alerts.alert("WARNING", "No trades executed for 1 hour")
            last_trade_ts = now_ts
        today = now_ts.date()
        if last_daily_summary_date is None or today > last_daily_summary_date:
            send_daily_summary(trades, equity)
            last_daily_summary_date = today
        max_observed_vol = max((float(v.get("value", 0.0)) for v in volatility_snapshot.values()), default=0.0)
        data_feed_ok = len(price_data) > 0
        inactivity_seconds = (now_ts - last_trade_ts).total_seconds()
        cgw = float(runtime_config.get("cumulative_gain_withdrawals", 0) or 0)
        pnl_total = float(equity + gain_pot - starting_capital + cgw)
        pnl_change = float(pnl_total - last_pnl_total)
        last_pnl_total = pnl_total
        risk_nav_eod = float(equity + gain_pot + cw)
        performance_alerts = check_performance(
            equity=risk_nav_eod,
            peak=float(dd_manager.peak_equity if dd_manager is not None else risk_nav_eod),
            pnl=pnl_total,
        )
        anomaly_alerts = detect_anomalies(
            {
                "time_since_trade": inactivity_seconds,
                "trade_count": execution_daily_count,
                "pnl_change": pnl_change,
                "data_feed_ok": data_feed_ok,
            }
        )
        user_rule_alerts = check_user_rules(
            {
                "pnl": pnl_total,
                "drawdown": float(drawdown),
                "trade_count": execution_daily_count,
                "time_since_trade": inactivity_seconds,
            }
        )
        response_events = []
        if float(drawdown) >= 0.10:
            response_events.append({"type": "CRITICAL_DRAWDOWN", "value": float(drawdown)})
        elif float(drawdown) >= 0.05:
            response_events.append({"type": "DRAWDOWN", "value": float(drawdown)})
        if execution_daily_count > 15:
            response_events.append({"type": "OVERTRADING", "value": execution_daily_count})
        if max_observed_vol > 0.03 and float(drawdown) < 0.10:
            response_events.append({"type": "VOLATILITY", "value": max_observed_vol})
        if int(failsafe_engine.errors) > 5:
            response_events.append({"type": "ERROR", "value": int(failsafe_engine.errors)})
        for event in response_events:
            event_type = str(event.get("type", "")).upper()
            preferred_action = get_best_response(event_type, dominant_scenario)
            runtime_config = auto_response_engine.handle(
                event,
                {"pnl_total": pnl_total},
                runtime_config,
                scenario=dominant_scenario,
                best_action=preferred_action,
            )
        if not response_events and float(drawdown) < 0.05 and max_observed_vol < 0.02 and data_feed_ok:
            runtime_config = auto_response_engine.recover(runtime_config)
        learned_outcomes = auto_response_engine.evaluate_learning(current_pnl=pnl_total)
        for item in learned_outcomes:
            log_event(
                f"Learning outcome {item['event']} / {item['action']} ({item['scenario']}): {item['outcome']:.2f}",
                "INFO",
            )
        for alert_event in [*performance_alerts, *anomaly_alerts, *user_rule_alerts]:
            msg = str(alert_event.get("message", "") or "")
            lvl = str(alert_event.get("level", "WARNING") or "WARNING").upper()
            meta = alert_event.get("meta", {}) or {}
            dedupe_key = f"{lvl}:{msg}:{meta.get('rule_id', '')}"
            now_sec = time.time()
            if (now_sec - float(alert_last_sent_ts.get(dedupe_key, 0.0))) < 300:
                continue
            alert_last_sent_ts[dedupe_key] = now_sec
            log_event(msg, lvl, meta=meta)
        primary_symbol = str(symbols[0]) if symbols else "BTC-USD"
        meta_snapshot = strategy_snapshot(symbol=primary_symbol, scenario=dominant_scenario)
        allocation_snapshot = {
            "scenario": dominant_scenario,
            "symbol": primary_symbol,
            "allocations": compute_allocations(symbol=primary_symbol, scenario=dominant_scenario, strategies=["TREND", "MR"]),
        }
        ensemble_snapshot = dict(latest_ensemble_by_symbol.get(primary_symbol, {}))
        ensemble_snapshot["calibration"] = ensemble_calibration_engine.snapshot()
        ensemble_snapshot["meta_weights"] = runtime_config.get("meta_weights") or default_meta_weights()
        ensemble_snapshot["meta_weights_blended"] = blend_meta_weights(runtime_config.get("meta_weights"))
        ensemble_snapshot["feature_importance"] = feature_importance_snapshot()
        ensemble_snapshot["confidence_calibrator"] = calibrator_snapshot()
        auto_response_snapshot = {
            "active": bool(
                (not bool(runtime_config.get("trading_enabled", True)))
                or float(runtime_config.get("size_multiplier", 1.0)) < 0.99
                or float(runtime_config.get("confidence_threshold", 0.6)) > 0.61
                or int(runtime_config.get("cooldown", 300)) > 300
            ),
            "active_responses": auto_response_engine.active_responses[-30:],
            "last_applied": auto_response_engine.last_applied,
            "scenario": dominant_scenario,
            "best_responses": {
                "DRAWDOWN": best_response_summary("DRAWDOWN", dominant_scenario),
                "VOLATILITY": best_response_summary("VOLATILITY", dominant_scenario),
                "OVERTRADING": best_response_summary("OVERTRADING", dominant_scenario),
                "ERROR": best_response_summary("ERROR", dominant_scenario),
            },
            "meta_learning": meta_snapshot,
            "meta_allocation": allocation_snapshot,
            "ensemble": ensemble_snapshot,
            "config": runtime_config,
        }
        dd_signed = -abs(float(drawdown))
        failsafe_reason = failsafe_engine.check(
            drawdown=dd_signed,
            trade_count=execution_daily_count,
            inactivity_seconds=inactivity_seconds,
            data_feed_ok=data_feed_ok,
            max_volatility=max_observed_vol,
            execution_mode=execution_mode,
        )
        _fail_cd = float(os.getenv("FAILSAFE_TRIGGER_COOLDOWN_SEC", "30"))
        if failsafe_reason and not failsafe_trigger_cooldown_ok(
            last_failsafe_trigger_ts, now_ts=time.time(), cooldown_sec=_fail_cd
        ):
            failsafe_reason = None
        if failsafe_reason:
            last_failsafe_trigger_ts = time.time()
            failsafe_snapshot = {
                "errors": int(failsafe_engine.errors),
                "status": "STOPPED",
                "reason": failsafe_reason,
            }
            log_step({"time": _now(), "action": "FAILSAFE_STOP", "reason": failsafe_reason})
            shutdown_bot(
                failsafe_reason,
                alert_fn=alerts.alert,
                save_state_fn=save_sim_state,
                persist_extra={
                    "failsafe_snapshot": failsafe_snapshot,
                    "cooldown_snapshot": cooldown_snapshot,
                    "execution_snapshot": execution_snapshot,
                    "execution_mode": execution_mode,
                    "execution_daily_count": execution_daily_count,
                    "execution_daily_date": execution_daily_date,
                    "exchange_sync_snapshot": exchange_sync_snapshot,
                    "auto_response_snapshot": auto_response_snapshot,
                },
            )
            wake.wait(2)
            continue
        sync_failsafe_clear_nonce(load_sim_state())
        if last_failsafe_errors_clear_nonce is not None:
            runtime_config["failsafe_errors_clear_nonce"] = last_failsafe_errors_clear_nonce
        failsafe_snapshot = {
            "errors": int(failsafe_engine.errors),
            "status": "RUNNING",
            "reason": "",
        }
        runtime_config["latest_ensemble_by_symbol_api"] = build_latest_ensemble_api_map(
            latest_ensemble_by_symbol
        )
        _persist_common = dict(
            current_exposure=total_exposure,
            drawdown=drawdown,
            drawdown_mode=dd_mode,
            recovery_drawdown=recovery_drawdown,
            recovery_mode=recovery_mode,
            volatility_snapshot=volatility_snapshot,
            correlation_snapshot=correlation_snapshot,
            risk_warning=risk_warning,
            cooldown_snapshot=cooldown_snapshot,
            execution_snapshot=execution_snapshot,
            execution_mode=execution_mode,
            execution_daily_count=execution_daily_count,
            execution_daily_date=execution_daily_date,
            exchange_sync_snapshot=exchange_sync_snapshot,
            failsafe_snapshot=failsafe_snapshot,
            runtime_config=runtime_config,
            auto_response_snapshot=auto_response_snapshot,
            system_status="RUNNING",
            shutdown_reason="",
            brain_score=score,
            brain_mode=mode,
            brain_max_exposure=max_exposure,
            brain_max_positions=max_positions,
            profit_lock_triggered=sorted(triggered_levels),
            last_lock_amount=last_lock_amount,
            market_sentiment=market_sentiment,
            news_risk_score=news_scores["risk"],
            news_positive_score=news_scores["positive"],
            updated_at=_now(),
        )
        persist_reentry_states(runtime_config, reentry_states)
        if use_home_ledger:
            save_sim_state(
                home_equity=equity,
                home_gain_pot=gain_pot,
                home_peak_equity=dd_manager.peak_equity,
                **_persist_common,
            )
        else:
            save_sim_state(
                equity=equity,
                gain_pot=gain_pot,
                peak_equity=dd_manager.peak_equity,
                **_persist_common,
            )
        prev_iter_drawdown = float(drawdown)
        wake.wait(poll_seconds)


if __name__ == "__main__":
    run_sim_loop()
