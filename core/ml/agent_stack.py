"""
Coherent multi-agent + hierarchical + risk-gated interface for the sim loop.

This module does not replace ensemble / exit ML — it *wraps* decisions with:
  - Strategy mode (TREND / MEAN_REVERSION / SCALP) for meta-control
  - Entry vs exit separation (facade + masking)
  - Risk state + action masks + RL execution gates

Phases (runtime_config, no separate codebase):
  1) Offline / batch: export historical (s,a,r,s') from sim DB and call DQN/table trainers out-of-loop.
  2) Shadow: rl_master_enabled True, rl_shadow_mode True — RL exit policy runs for telemetry (ml_exit)
     but rl_exit_may_execute stays False so no RL-driven closes.
  3) Live fine-tune: rl_exit_execution_enabled True plus rl_execution_min_stability / rl_execution_max_drawdown.

Hard safety (stop / trailing / TP) remains in sim_runner before any RL exit execution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

StrategyMode = Literal["TREND", "MEAN_REVERSION", "SCALP"]
EntryAction = Literal["BUY", "WAIT"]
ExitAction = Literal["HOLD", "EXIT", "PARTIAL_EXIT"]


@dataclass(frozen=True)
class RiskState:
    equity: float
    drawdown: float
    exposure_usd: float
    volatility: float
    dd_mode: str


def build_risk_state(
    *,
    equity: float,
    drawdown: float,
    exposure_usd: float,
    volatility: float,
    dd_mode: str,
) -> RiskState:
    return RiskState(
        equity=float(equity),
        drawdown=float(drawdown),
        exposure_usd=float(exposure_usd),
        volatility=float(volatility),
        dd_mode=str(dd_mode),
    )


def predict_strategy_mode(
    *,
    scenario: str,
    market_regime: str,
    bar_volatility: float,
    dominant_strategy: str,
    mtf_score: float | None = None,
) -> StrategyMode:
    """
    Hierarchical control: map scenario + regime + vol into a coarse mode.
    SCALP: elevated vol or very short-horizon MTF score when available.
    MEAN_REVERSION: range regime or MR-dominant.
    TREND: default directional.
    """
    ds = str(dominant_strategy or "").upper()
    scen = str(scenario or "").upper()
    reg = str(market_regime or "").upper()
    bv = abs(float(bar_volatility))
    if bv > 0.028 or reg == "HIGH_VOL":
        return "SCALP"
    if reg == "RANGE" or "MR" in ds or "MEAN" in scen or "REVERS" in scen:
        return "MEAN_REVERSION"
    if mtf_score is not None and float(mtf_score) < 0.35:
        return "MEAN_REVERSION"
    return "TREND"


def mask_entry_on_drawdown(portfolio_drawdown: float, max_dd: float) -> bool:
    """If True, new entries should be blocked (BUY masked)."""
    return float(portfolio_drawdown) > float(max_dd)


def predict_entry_decision(
    *,
    has_position: bool,
    raw_ensemble_action: str,
    confidence: float,
    strategy_mode: StrategyMode,
) -> dict[str, Any]:
    """
    Entry agent facade: BUY | WAIT + confidence (long-only book; no short entry here).
    When has_position, entry agent is inactive (exit agent owns the position).
    """
    if has_position:
        return {"action": "WAIT", "confidence": float(confidence), "strategy_mode": strategy_mode, "active": False}
    ra = str(raw_ensemble_action or "WAIT").upper()
    if ra == "BUY":
        return {"action": "BUY", "confidence": float(confidence), "strategy_mode": strategy_mode, "active": True}
    return {"action": "WAIT", "confidence": float(confidence), "strategy_mode": strategy_mode, "active": True}


def predict_exit_decision(
    *,
    source: str,
    action: str,
    confidence: float,
    score: float,
    regime: str | None = None,
) -> dict[str, Any]:
    """Exit agent facade — mirrors ml_exit payload for a single source."""
    return {
        "source": str(source),
        "action": str(action),
        "confidence": float(confidence),
        "score": float(score),
        "regime": regime,
    }


def execution_stability(recent_trade_pnls: list[float], min_trades: int = 8) -> float:
    """
    Proxy for 'stability' in [0, 1]: win rate of recent closed trades.
    Returns 0.5 if not enough data (neutral).
    """
    if len(recent_trade_pnls) < min_trades:
        return 0.5
    wins = sum(1 for x in recent_trade_pnls[-50:] if float(x) > 0.0)
    n = len(recent_trade_pnls[-50:])
    return wins / max(n, 1)


def rl_exit_may_execute(
    rc: dict[str, Any],
    *,
    portfolio_drawdown: float,
    stability: float,
) -> bool:
    """
    Live fine-tuning gate: RL may close positions only if execution flags and risk gates pass.
    Shadow mode always blocks execution here (handled by caller too).
    """
    if not bool(rc.get("rl_master_enabled", False)):
        return False
    if not bool(rc.get("rl_exit_enabled", False)):
        return False
    if not bool(rc.get("rl_exit_execution_enabled", False)):
        return False
    if bool(rc.get("rl_shadow_mode", False)):
        return False
    if float(portfolio_drawdown) > float(rc.get("rl_execution_max_drawdown", 0.15)):
        return False
    if stability < float(rc.get("rl_execution_min_stability", 0.85)):
        return False
    return True


def apply_scalp_tightening(runtime_config: dict[str, Any], mode: StrategyMode) -> dict[str, Any]:
    """Optional: tighten stops for SCALP mode (returns updated config copy)."""
    if mode != "SCALP":
        return dict(runtime_config)
    out = dict(runtime_config)
    out["trailing_stop_pct"] = min(float(out.get("trailing_stop_pct", 0.02)), 0.015)
    out["stop_loss_pct"] = min(float(out.get("stop_loss_pct", 0.02)), 0.015)
    return out
