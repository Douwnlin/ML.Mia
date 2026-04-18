"""
Blend top-K strategy signals into one composite signal + confidence (multi-strategy execution).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.ensemble_engine import StandardSignal, standardize_signal
from core.runtime_health import traced
from core.strategy_registry import all_strategies


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _registry_name_for_vote(v: StandardSignal) -> str:
    st = str(v.strategy or "").upper()
    for spec in all_strategies():
        if spec.ensemble_tag.upper() == st:
            return spec.name
    return st.lower()


@dataclass
class BlendResult:
    votes: list[StandardSignal]
    meta: dict[str, Any]


def _disagreement_no_trade(
    sigs: list[float],
    *,
    signal_disagreement: float,
    opposing_threshold: float,
) -> tuple[bool, str]:
    """
    True → do not trade: top strategies materially conflict (low-quality setup).
    """
    if len(sigs) < 2:
        return False, ""
    spread = max(sigs) - min(sigs)
    ot = float(opposing_threshold)
    pos = sum(1 for s in sigs if float(s) > ot)
    neg = sum(1 for s in sigs if float(s) < -ot)
    has_bull = any(float(s) > ot for s in sigs)
    has_bear = any(float(s) < -ot for s in sigs)
    # Opposing camps among top strategies (instant filter)
    if has_bull and has_bear:
        return True, f"opposing_signals (>{ot:.2f} / <-{ot:.2f})"
    # Wide spread with both directions represented
    if spread > float(signal_disagreement) and pos > 0 and neg > 0:
        return True, f"signal_spread={spread:.2f}>{signal_disagreement:.2f}"
    return False, ""


@traced("strategy_blender.blend")
def blend_top_strategies(
    votes: list[StandardSignal],
    scores: dict[str, float],
    *,
    top_k: int = 3,
    signal_disagreement: float = 1.0,
    opposing_signal_threshold: float = 0.18,
    min_blended_confidence: float = 0.08,
    buy_threshold: float = 0.12,
    sell_threshold: float = -0.12,
) -> BlendResult:
    """
    Keep top-K by strategy scores, normalize weights, blend signal & confidence.
    Strong directional disagreement → HOLD + disagreement_no_trade (execution must not open).
    """
    reasoning: list[str] = []
    if not votes or not scores:
        return BlendResult(
            votes=[],
            meta={
                "action": "HOLD",
                "confidence": 0.0,
                "disagreement_no_trade": False,
                "strategies_used": [],
                "blended_strategies": [],
                "reasoning": ["no votes to blend"],
            },
        )

    keyed: list[tuple[str, StandardSignal, float]] = []
    for v in votes:
        rk = _registry_name_for_vote(v)
        sc = float(scores.get(rk, scores.get(rk.lower(), 0.01)))
        keyed.append((rk, v, max(1e-9, sc)))

    keyed.sort(key=lambda t: t[2], reverse=True)
    k_take = max(1, min(int(top_k), len(keyed)))
    top = keyed[:k_take]

    total = sum(t[2] for t in top) or 1.0
    weights = {t[0]: t[2] / total for t in top}

    sigs = [float(t[1].signal) for t in top]
    confs = [float(t[1].confidence) for t in top]
    block, d_reason = _disagreement_no_trade(
        sigs,
        signal_disagreement=signal_disagreement,
        opposing_threshold=opposing_signal_threshold,
    )
    if block:
        reasoning.append(f"disagreement filter → NO TRADE ({d_reason})")
        hold = standardize_signal("BLENDED", None, min_blended_confidence)
        hold.performance_weight = 1.0
        return BlendResult(
            votes=[hold],
            meta={
                "action": "HOLD",
                "confidence": float(min_blended_confidence),
                "final_signal": 0.0,
                "disagreement_no_trade": True,
                "disagreement_reason": d_reason,
                "strategies_used": [t[0] for t in top],
                "capital_weights": weights,
                "blended_strategies": [t[0] for t in top],
                "reasoning": reasoning,
            },
        )

    final_signal = sum(float(t[1].signal) * weights[t[0]] for t in top)
    final_confidence = sum(float(t[1].confidence) * weights[t[0]] for t in top)
    final_signal = _clamp(final_signal, -1.0, 1.0)
    final_confidence = _clamp(final_confidence, 0.0, 1.0)

    if final_confidence < min_blended_confidence:
        reasoning.append("blended confidence too low → HOLD")
        action = "HOLD"
    elif final_signal > buy_threshold:
        action = "BUY"
    elif final_signal < sell_threshold:
        action = "SELL"
    else:
        action = "HOLD"

    side = "long" if action == "BUY" else "short" if action == "SELL" else None
    blended_vote = standardize_signal("BLENDED", side, final_confidence if action != "HOLD" else final_confidence)
    blended_vote.signal = _clamp(final_signal, -1.0, 1.0)
    blended_vote.performance_weight = 1.0

    reasoning.append(
        f"blended top-{len(top)}: signal={final_signal:.3f} conf={final_confidence:.3f} → {action}"
    )

    return BlendResult(
        votes=[blended_vote],
        meta={
            "action": action,
            "confidence": round(final_confidence, 4),
            "final_signal": round(final_signal, 5),
            "disagreement_no_trade": False,
            "strategies_used": [t[0] for t in top],
            "capital_weights": {k: round(float(v), 4) for k, v in weights.items()},
            "blended_strategies": [t[0] for t in top],
            "reasoning": reasoning,
        },
    )
