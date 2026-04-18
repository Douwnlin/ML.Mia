"""
Regime + performance + feature-alignment strategy selection with anti-churn lock.
"""

from __future__ import annotations

import time
from typing import Any

from core.ensemble_engine import StandardSignal, standardize_signal
from core.feature_importance import ranked_features
from core.runtime_health import traced
from core.strategy_performance_tracker import (
    adaptation_weight,
    performance_score,
    regime_boost_multiplier,
)
from core.strategy_registry import StrategySpec, all_strategies, get_strategy, is_disabled


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _regime_bucket(mia_regime: str) -> str:
    return str(mia_regime or "TREND").upper()


def _filter_for_regime(mia_regime: str, specs: list[StrategySpec]) -> list[StrategySpec]:
    m = _regime_bucket(mia_regime)
    if m == "HIGH_VOL":
        return [s for s in specs if s.name == "volatility"]
    if m == "RANGE":
        return [s for s in specs if s.name == "mean_reversion"]
    return [s for s in specs if s.name in ("momentum", "breakout")]


def _union_regime_candidates(
    current_regime: str,
    predicted_regime: str | None,
    predict_confidence: float,
    specs: list[StrategySpec],
) -> tuple[list[StrategySpec], set[str]]:
    """Union current + predicted pools when prediction is confident (anticipatory bias)."""
    cur = _filter_for_regime(current_regime, specs)
    pc = float(predict_confidence or 0.0)
    if not predicted_regime or pc < 0.42:
        return cur, {s.name for s in cur}
    pred_list = _filter_for_regime(str(predicted_regime), specs)
    pred_names = {s.name for s in pred_list}
    seen: set[str] = set()
    out: list[StrategySpec] = []
    for s in cur + pred_list:
        if s.name not in seen:
            seen.add(s.name)
            out.append(s)
    return out, pred_names


def _action_to_side(action: str) -> str | None:
    a = str(action or "WAIT").upper()
    if a == "BUY":
        return "long"
    if a == "SELL":
        return "short"
    return None


def _feature_alignment(spec: StrategySpec, ranked: list[dict[str, Any]]) -> float:
    if not ranked:
        return 0.5
    imp = {str(r.get("feature", "")): float(r.get("importance", 0.5)) for r in ranked}
    keys = spec.feature_keys
    vals = [float(imp.get(k, 0.45)) for k in keys]
    return _clamp(sum(vals) / max(1, len(vals)), 0.0, 1.0)


def _regime_match_weight(spec: StrategySpec, mia_regime: str) -> float:
    m = _regime_bucket(mia_regime)
    exp = [str(x).upper() for x in spec.expected_regime]
    if spec.type == "UNIVERSAL":
        return 1.0 if m in exp or "HIGH_VOL" in exp else 0.4
    if m in exp:
        return 1.0
    return 0.28


def _apply_lock(
    symbol: str,
    scores: dict[str, float],
    mia_regime: str,
    drawdown_delta: float,
    lock_state: dict[str, Any],
    runtime_config: dict,
) -> tuple[dict[str, float], list[str]]:
    reasoning: list[str] = []
    rc = runtime_config or {}
    min_trades = int(rc.get("strategy_lock_min_trades", 3))
    dd_unlock = float(rc.get("strategy_lock_dd_unlock", 0.025))
    force = drawdown_delta > dd_unlock
    sym = str(symbol)
    prev = lock_state.get(sym)
    m = _regime_bucket(mia_regime)

    if force and prev:
        lock_state.pop(sym, None)
        reasoning.append("strategy lock cleared: drawdown spike")
        prev = None

    if prev and not force:
        if m != str(prev.get("regime", "")).upper():
            lock_state.pop(sym, None)
            reasoning.append("strategy lock cleared: regime change")
            prev = None
        elif int(prev.get("trades_remaining", 0)) > 0:
            locked_name = str(prev.get("name", ""))
            if locked_name in scores:
                for k in list(scores.keys()):
                    scores[k] = float(scores[k]) * 0.18
                scores[locked_name] = max(float(scores.get(locked_name, 0.01)), 0.88)
                reasoning.append(f"strategy lock: favoring {locked_name} ({prev.get('trades_remaining')} trades left)")
                return scores, reasoning

    if not scores:
        return scores, reasoning

    best = max(scores, key=lambda k: float(scores[k]))
    lock_state[sym] = {
        "name": best,
        "trades_remaining": max(1, min_trades),
        "regime": m,
        "locked_at": time.time(),
    }
    reasoning.append(f"strategy selected: {best} (lock {min_trades} trades)")
    return scores, reasoning


def note_strategy_entry_executed(symbol: str, lock_state: dict[str, Any]) -> None:
    """Decrement lock after a new position opens (anti-churn trade count)."""
    sym = str(symbol)
    e = lock_state.get(sym)
    if not e:
        return
    tr = int(e.get("trades_remaining", 0)) - 1
    if tr <= 0:
        lock_state.pop(sym, None)
    else:
        e["trades_remaining"] = tr
        lock_state[sym] = e


def build_ranked_importance() -> list[dict[str, Any]]:
    try:
        return ranked_features()
    except Exception:
        return []


@traced("strategy_selector_engine.select")
def select_strategies_for_ensemble(
    *,
    df: Any,
    features: dict[str, float],
    scenario: str,
    mia_regime: str,
    symbol: str,
    lock_state: dict[str, Any],
    runtime_config: dict,
    wr_global: float,
    drawdown_delta: float,
    predicted_regime: str | None = None,
    regime_predict_confidence: float = 0.0,
) -> tuple[list[StandardSignal], dict[str, Any]]:
    """
    Returns StandardSignals for ensemble.combine + metadata for UI / positions.
    """
    rc = runtime_config or {}
    reasoning: list[str] = []

    if not bool(rc.get("dynamic_strategy_enabled", True)):
        return [], {"dynamic": False, "reasoning": ["dynamic_strategy_disabled"]}

    ranked = build_ranked_importance()
    specs = all_strategies()
    filtered, pred_names = _union_regime_candidates(
        mia_regime,
        predicted_regime,
        float(regime_predict_confidence or 0.0),
        specs,
    )
    reasoning.append(
        f"regime {_regime_bucket(mia_regime)}"
        + (
            f" | predicted {str(predicted_regime).upper()} (conf={float(regime_predict_confidence):.2f})"
            if predicted_regime and float(regime_predict_confidence) >= 0.42
            else ""
        )
        + f" → candidates: {[s.name for s in filtered]}"
    )

    if wr_global < float(rc.get("strategy_recent_wr_cutoff", 0.38)):
        reasoning.append("global recent win rate low → score dampen")
    damp = 0.72 if wr_global < float(rc.get("strategy_recent_wr_cutoff", 0.38)) else 1.0

    scores: dict[str, float] = {}
    exec_cache: dict[str, dict[str, Any]] = {}

    for spec in filtered:
        if is_disabled(spec.name, rc):
            reasoning.append(f"skip disabled: {spec.name}")
            continue
        if not spec.enabled:
            continue
        try:
            ex = spec.execute(features, df)
        except Exception:
            continue
        exec_cache[spec.name] = ex
        conf = _clamp(float(ex.get("confidence", 0.0) or 0.0), 0.0, 1.0)
        if str(ex.get("action", "WAIT")).upper() == "WAIT" and conf < float(rc.get("strategy_min_exec_confidence", 0.12)):
            base = 0.04
        else:
            perf = performance_score(spec.name, mia_regime)
            fa = _feature_alignment(spec, ranked)
            rm = _regime_match_weight(spec, mia_regime)
            base = 0.40 * perf + 0.32 * fa + 0.28 * rm
            base *= adaptation_weight(
                spec.name,
                win_rate_floor=float(rc.get("strategy_adapt_wr_floor", 0.34)),
                min_trades_disable=int(rc.get("strategy_adapt_min_trades", 10)),
            )
            base *= regime_boost_multiplier(spec.name, mia_regime)
            base *= damp
            if (
                predicted_regime
                and float(regime_predict_confidence) >= 0.48
                and spec.name in pred_names
            ):
                base *= 1.0 + 0.12 * float(regime_predict_confidence)
        scores[spec.name] = max(1e-6, float(base) * (0.35 + 0.65 * conf))

    scores, lock_reason = _apply_lock(symbol, scores, mia_regime, drawdown_delta, lock_state, rc)
    reasoning.extend(lock_reason)

    floor = float(rc.get("strategy_score_floor", 0.12))
    if not scores or max(float(v) for v in scores.values()) < floor:
        reasoning.append(f"all scores below floor {floor} → defensive WAIT weights")
        return [], {
            "dynamic": True,
            "strategy": None,
            "action": "WAIT",
            "confidence": 0.0,
            "regime": mia_regime,
            "reasoning": reasoning,
            "raw_scores": {k: round(float(v), 6) for k, v in scores.items()},
            "scores": {k: round(float(v), 4) for k, v in scores.items()},
        }

    total = sum(float(v) for v in scores.values()) or 1.0
    votes: list[StandardSignal] = []
    for spec in filtered:
        if spec.name not in scores or spec.name not in exec_cache:
            continue
        ex = exec_cache[spec.name]
        w = float(scores[spec.name]) / total
        sig = standardize_signal(
            spec.ensemble_tag,
            _action_to_side(str(ex.get("action", "WAIT"))),
            float(ex.get("confidence", 0.0) or 0.0),
        )
        sig.performance_weight = _clamp(w, 0.05, 1.0)
        votes.append(sig)

    best = max(scores, key=lambda k: float(scores[k]))
    best_spec = get_strategy(best)
    best_ex = exec_cache.get(best, {"action": "WAIT", "confidence": 0.0})
    meta = {
        "dynamic": True,
        "strategy": best,
        "registry_tag": best_spec.ensemble_tag if best_spec else best.upper(),
        "action": str(best_ex.get("action", "WAIT")).upper(),
        "confidence": round(float(best_ex.get("confidence", 0.0) or 0.0), 4),
        "regime": mia_regime,
        "strategy_confidences": {
            k: round(float(v.get("confidence", 0.0) or 0.0), 4) for k, v in exec_cache.items()
        },
        "reasoning": reasoning
        + [
            f"top: {best} (align regime + features + performance)",
        ],
        "raw_scores": {k: round(float(v), 6) for k, v in scores.items()},
        "scores": {k: round(float(v) / total, 4) for k, v in scores.items()},
    }
    return votes, meta
