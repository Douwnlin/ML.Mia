from core.config_runtime import clamp_runtime_config


def apply_scenario_response(event_type: str, scenario: str, config: dict) -> tuple[dict, str]:
    out = clamp_runtime_config(config)
    event = str(event_type or "").upper()
    scn = str(scenario or "UNKNOWN").upper()

    if event == "DRAWDOWN":
        if "TREND" in scn:
            out["size_multiplier"] = float(out["size_multiplier"] * 0.7)
            return clamp_runtime_config(out), "reduce_size_light"
        if "RANGE" in scn:
            out["size_multiplier"] = float(out["size_multiplier"] * 0.5)
            return clamp_runtime_config(out), "reduce_size_strong"
        out["size_multiplier"] = float(out["size_multiplier"] * 0.6)
        return clamp_runtime_config(out), "reduce_size"

    if event == "VOLATILITY":
        bump = 0.15 if "VOLATILE" in scn else 0.1
        out["confidence_threshold"] = float(out["confidence_threshold"] + bump)
        return clamp_runtime_config(out), "tighten_entries"

    if event == "OVERTRADING":
        out["cooldown"] = int(max(out["cooldown"], 600))
        return clamp_runtime_config(out), "increase_cooldown"

    if event == "CRITICAL_DRAWDOWN":
        # Risk mode: tighten entries and shrink size — do not halt trading (ERROR still pauses below).
        out["confidence_threshold"] = float(min(0.95, out["confidence_threshold"] + 0.12))
        out["size_multiplier"] = float(out["size_multiplier"] * 0.25)
        out["max_concurrent_positions"] = 1
        out["trading_enabled"] = True
        return clamp_runtime_config(out), "critical_risk_tighten"

    if event == "ERROR":
        out["trading_enabled"] = False
        return clamp_runtime_config(out), "pause_trading"

    return clamp_runtime_config(out), "none"
