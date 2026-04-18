"""
System-level pipeline restart hooks (cache flush, health reset). Does not wipe sim trades unless explicitly reset_sim.
"""

from __future__ import annotations

from datetime import datetime, timezone

from core.logger import log_event
from core.persistence import load_sim_state, save_sim_state
from data.multi_tf_fetcher import clear_multi_tf_cache


def restart_pipeline(*, reset_sim_state: bool = False) -> dict[str, object]:
    """
    Clear multi-TF cache, mark restart in runtime_config, optionally reset paper DB via reset_sim (destructive).
    """
    clear_multi_tf_cache()
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    rc["pipeline_restarted_at"] = datetime.now(timezone.utc).isoformat()
    save_sim_state(runtime_config=rc)

    if reset_sim_state:
        from core.persistence import reset_sim

        sym = str(s.get("symbol") or "BTC-USD")
        syms = s.get("symbols") or [sym]
        reset_sim(
            starting_capital=float(s.get("starting_capital", 10000) or 10000),
            symbol=sym,
            symbols=list(syms) if isinstance(syms, list) else [sym],
            max_pos_pct=float(s.get("max_pos_pct", 0.02) or 0.02),
            timeframe=str(s.get("timeframe", "1m") or "1m"),
        )
        log_event("Pipeline restart: reset_sim applied", "WARNING")

    log_event("Pipeline restarted (multi_tf cache cleared)", "INFO")
    return {"ok": True, "reset_sim": reset_sim_state}


def restart_function(name: str) -> None:
    """Best-effort per-function refresh used by control panel + auto-healing."""
    from core.runtime_health import clear_function_metrics

    clear_function_metrics(name)
    if name in ("fetch_multi_tf", "compute_score", "apply_multi_tf_to_ensemble"):
        clear_multi_tf_cache()
    log_event(f"Runtime function restart: {name}", "INFO")
