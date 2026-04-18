"""Execution / chart intervals aligned with Coinbase (CCXT) native timeframes."""

ALLOWED_EXECUTION_TIMEFRAMES = frozenset({"1m", "5m", "15m", "auto"})


def normalize_execution_timeframe(tf: str | None) -> str:
    """Map legacy 10m → 15m; preserve *auto*; unknown values fall back to 1m."""
    t = (tf or "1m").strip()
    if t == "10m":
        return "15m"
    if t in ALLOWED_EXECUTION_TIMEFRAMES:
        return t
    return "1m"


def candle_timeframe_for_data(sim_state: dict) -> str:
    """Concrete TF for OHLCV (never *auto*). Uses last auto resolution from runtime_config."""
    tf = normalize_execution_timeframe(sim_state.get("timeframe", "1m"))
    if tf != "auto":
        return tf
    rc = sim_state.get("runtime_config") or {}
    eff = rc.get("auto_execution_timeframe")
    concrete = normalize_execution_timeframe(eff if eff else "1m")
    return "1m" if concrete == "auto" else concrete
