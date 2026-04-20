from core.decision_api_fields import merge_api_quality_fields
from core.explainer import explain_trade
from core.persistence import load_sim_state, load_sim_trades
from core.runtime_health import traced


@traced("build_latest_decision")
def build_latest_decision(symbol: str | None = None) -> dict:
    """Human-readable decision line aligned with ensemble + chart markers when sim state exists."""
    state = load_sim_state()
    trades = load_sim_trades(limit=1)
    latest_trade = trades[0] if trades else {}
    rc = state.get("runtime_config") or {}
    ar = state.get("auto_response_snapshot") or {}
    ensemble = ar.get("ensemble") if isinstance(ar.get("ensemble"), dict) else {}
    meta = ar.get("meta_learning") if isinstance(ar.get("meta_learning"), dict) else {}

    sym = str(symbol or state.get("symbol") or "BTC-USD").strip().replace("/", "-")

    chart_raw = rc.get("chart_decisions") or []
    last_cd = None
    if isinstance(chart_raw, list):
        for x in reversed(chart_raw):
            if isinstance(x, dict) and str(x.get("symbol", "")).replace("/", "-") == sym:
                last_cd = x
                break

    scenario_guess = str(
        ensemble.get("scenario")
        or meta.get("scenario")
        or latest_trade.get("scenario")
        or "UNKNOWN"
    ).upper()
    if "TREND" in scenario_guess:
        scenario_norm = "TREND"
    elif "RANGE" in scenario_guess:
        scenario_norm = "RANGE"
    else:
        scenario_norm = "UNKNOWN"

    strategy = str(
        ensemble.get("dominant_strategy")
        or meta.get("selected_strategy")
        or latest_trade.get("strategy")
        or "WAIT"
    )
    conf_raw = ensemble.get("confidence")
    if conf_raw is not None:
        confidence = float(conf_raw)
    else:
        confidence = 0.75 if scenario_norm in {"TREND", "RANGE"} else 0.45

    features = {
        "ema_trend": "up" if float(state.get("brain_score", 0.0) or 0.0) >= 0.5 else "down",
    }
    exec_mode = str(state.get("execution_mode", "SIM") or "SIM").upper()
    # SIM: drawdown STOP still updates state but does not block signals or the Brain panel
    # so paper trading can keep exploring strategies.
    dd_is_stop = str(state.get("drawdown_mode", "NORMAL")).upper() == "STOP"
    filters = {
        "correlation_block": False,
        "risk_block": dd_is_stop and exec_mode != "SIM",
    }

    base = explain_trade(
        features=features,
        scenario=scenario_norm,
        strategy=strategy,
        confidence=confidence,
        filters=filters,
    )
    base["symbol"] = sym
    base["ensemble_action"] = str(ensemble.get("action", "WAIT"))
    if ensemble.get("raw_action") is not None:
        base["ensemble_raw_action"] = str(ensemble.get("raw_action"))
    base["final_signal"] = float(ensemble.get("final_signal", 0.0) or 0.0)
    base["disagreement"] = bool(ensemble.get("disagreement", False))
    if last_cd and isinstance(last_cd, dict):
        base["candle_decision"] = str(last_cd.get("decision", "hold"))
        base["candle_timestamp"] = int(last_cd.get("timestamp", 0) or 0)
    base.update(merge_api_quality_fields(sym, state))
    return base
