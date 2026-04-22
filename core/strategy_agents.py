"""
Multi-strategy agents: each maps features → {signal, confidence, reasoning}.
Orchestrator scores agents, applies regime alignment, selects best or top-2 weighted blend.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.agent_learning import normalize_learning_mode, predict_pwin_probability
from core.confidence_calibrator import calibrate as mia_calibrate_confidence
from core.learning_features import build_feature_vector_from_external_payload
from core.strategy_agent_performance import AGENT_IDS, recent_performance_score

_REGIME_ALIGNED: dict[str, tuple[str, ...]] = {
    "TREND": ("trend_agent", "momentum_agent"),
    "RANGE": ("mean_reversion_agent",),
    "HIGH_VOL": ("breakout_agent",),
}


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def _regime_alignment_multiplier(agent_id: str, regime_label: str) -> float:
    r = str(regime_label or "UNKNOWN").strip().upper()
    if r == "UNKNOWN" or not r:
        return 1.0
    for lab, aids in _REGIME_ALIGNED.items():
        if r == lab or lab in r:
            if agent_id in aids:
                return 1.12
    return 1.0


def agent_grade_and_size_factor(raw_confidence: float) -> tuple[str, float]:
    """A+ → 100%, A → 70%, B → 30%; below B uses conservative 10%."""
    c = _clamp01(raw_confidence)
    if c >= 0.72:
        return "A+", 1.0
    if c >= 0.50:
        return "A", 0.7
    if c >= 0.35:
        return "B", 0.3
    return "C", 0.1


@dataclass
class AgentDecision:
    agent_id: str
    signal: str
    confidence: float
    reasoning: list[str] = field(default_factory=list)


@dataclass
class MultiAgentResult:
    signal: str
    selection_score: float
    winner_p_win: float
    reasoning: list[str]
    primary_agent_id: str
    secondary_agent_id: str | None
    position_size_factor: float
    agent_grade: str
    score_proxy: float
    mode: str


@dataclass
class StrategyAgentContext:
    price: float
    rsi: float
    macd: float
    macd_sig: float
    sma20: float | None
    sma50: float | None
    bu: float | None
    bl: float | None
    fv: dict[str, Any] | None
    hist: list[float]
    regime_label: str


def momentum_agent(ctx: StrategyAgentContext) -> AgentDecision:
    macd_hist = ctx.macd - ctx.macd_sig
    r1 = r5 = 0.0
    if ctx.fv:
        r1 = float(ctx.fv.get("return_1m", 0.0) or 0.0)
        r5 = float(ctx.fv.get("return_5m", 0.0) or 0.0)
    thr = 0.00025 + abs(macd_hist) * 1e-6
    score = r1 * 45.0 + (r5 / 5.0) * 35.0 + macd_hist * 12.0 + (ctx.rsi - 50.0) / 180.0
    sig = "HOLD"
    if score > thr:
        sig = "BUY"
    elif score < -thr:
        sig = "SELL"
    conf = _clamp01(0.18 + min(0.72, abs(score) * 4.5))
    rs = [
        f"momentum_agent: r1={r1:.5f} r5={r5:.5f} macd_hist={macd_hist:.5f} score={score:.4f} -> {sig} (raw_conf={conf:.2f})."
    ]
    return AgentDecision("momentum_agent", sig, conf, rs)


def mean_reversion_agent(ctx: StrategyAgentContext) -> AgentDecision:
    z = 0.0
    if ctx.fv:
        z = float(ctx.fv.get("z_score", 0.0) or 0.0)
    band_pos = None
    if ctx.bu is not None and ctx.bl is not None and ctx.bu > ctx.bl:
        band_pos = (ctx.price - ctx.bl) / (ctx.bu - ctx.bl)
        if z == 0.0:
            mid = 0.5 * (ctx.bu + ctx.bl)
            sig_bb = max((ctx.bu - ctx.bl) / 4.0, 1e-9)
            z = (ctx.price - mid) / sig_bb
    sig = "HOLD"
    z_entry = 1.15
    if z < -z_entry or (band_pos is not None and band_pos < 0.12):
        sig = "BUY"
    elif z > z_entry or (band_pos is not None and band_pos > 0.88):
        sig = "SELL"
    conf = _clamp01(0.2 + min(0.68, abs(z) * 0.14))
    rs = [
        f"mean_reversion_agent: z={z:.3f} band_pos={band_pos} -> {sig} (raw_conf={conf:.2f})."
    ]
    return AgentDecision("mean_reversion_agent", sig, conf, rs)


def breakout_agent(ctx: StrategyAgentContext) -> AgentDecision:
    vol = float(ctx.fv.get("volatility", 0.0) or 0.0) if ctx.fv else 0.0
    ts = float(ctx.fv.get("trend_strength", 0.0) or 0.0) if ctx.fv else 0.0
    r1 = float(ctx.fv.get("return_1m", 0.0) or 0.0) if ctx.fv else 0.0
    sig = "HOLD"
    vol_hot = vol > 0.018
    impulse = abs(r1) > 0.00035 or abs(ts) > 0.11
    if vol_hot and impulse:
        if r1 > 0 or ts > 0.08:
            sig = "BUY"
        elif r1 < 0 or ts < -0.08:
            sig = "SELL"
    conf = _clamp01(0.22 + min(0.65, vol * 14.0 + abs(r1) * 900.0))
    rs = [
        f"breakout_agent: vol={vol:.4f} ts={ts:.4f} r1={r1:.5f} -> {sig} (raw_conf={conf:.2f})."
    ]
    return AgentDecision("breakout_agent", sig, conf, rs)


def trend_agent(ctx: StrategyAgentContext) -> AgentDecision:
    sig = "HOLD"
    conf = 0.25
    if ctx.sma20 is not None and ctx.sma50 is not None and abs(ctx.sma20 - ctx.sma50) > 1e-9:
        if ctx.sma20 > ctx.sma50 and ctx.price >= ctx.sma20 * 0.998:
            sig = "BUY"
            conf = 0.55 + min(0.35, (ctx.sma20 - ctx.sma50) / ctx.price * 80.0)
        elif ctx.sma20 < ctx.sma50 and ctx.price <= ctx.sma20 * 1.002:
            sig = "SELL"
            conf = 0.55 + min(0.35, (ctx.sma50 - ctx.sma20) / ctx.price * 80.0)
    elif ctx.fv:
        ts = float(ctx.fv.get("trend_strength", 0.0) or 0.0)
        if ts > 0.1:
            sig = "BUY"
            conf = _clamp01(0.42 + min(0.45, ts * 2.2))
        elif ts < -0.1:
            sig = "SELL"
            conf = _clamp01(0.42 + min(0.45, abs(ts) * 2.2))
    conf = _clamp01(conf)
    rs = [f"trend_agent: SMA/fallback trend -> {sig} (raw_conf={conf:.2f})."]
    return AgentDecision("trend_agent", sig, conf, rs)


def _agent_pwin(
    *,
    payload: dict[str, Any],
    fv_dict: dict[str, Any] | None,
    signal: str,
    pred_regime: str | None,
    exe_mode: str,
    entry_q_est: float,
    vol_proxy: float,
    regime_uncertain: bool,
    agent_id: str,
    p_override: float | None,
) -> float:
    if p_override is not None:
        return _clamp01(float(p_override))
    vec = build_feature_vector_from_external_payload(
        payload,
        signal_hint=signal,
        fv_dict=fv_dict,
        predicted_regime=pred_regime,
    )
    return predict_pwin_probability(
        mode=exe_mode,
        feature_vector=vec,
        entry_quality=entry_q_est,
        predicted_regime=pred_regime,
        strategy=str(agent_id)[:48],
        volatility_proxy=vol_proxy,
        drawdown_proxy=0.0,
        stability_proxy=0.55 if not regime_uncertain else 0.42,
    )


def run_multi_agent_stack(
    *,
    payload: dict[str, Any],
    ext: dict[str, Any],
    ctx: StrategyAgentContext,
    exe_mode: str,
    pred_regime_agent: str | None,
    regime_uncertain: bool,
    p_win_override: float | None,
    entry_q_est_base: float,
    vol_proxy: float,
) -> MultiAgentResult:
    mode = str(ext.get("multi_agent_mode") or "best").strip().lower()
    if mode not in ("best", "top2"):
        mode = "best"
    min_agent_raw = float(ext.get("multi_agent_min_agent_confidence") or 0.18)
    min_agent_raw = max(0.05, min(min_agent_raw, 0.55))
    min_select = float(ext.get("multi_agent_min_selection_score") or 0.28)
    min_select = max(0.12, min(min_select, 0.55))

    agents = (momentum_agent, mean_reversion_agent, breakout_agent, trend_agent)
    decisions = [fn(ctx) for fn in agents]
    fv_dict = ctx.fv if isinstance(ctx.fv, dict) else None

    ranked: list[tuple[float, AgentDecision, float, float]] = []
    lines: list[str] = ["Multi-agent stack: scoring directional agents."]

    for d in decisions:
        if d.signal == "HOLD":
            continue
        raw = float(d.confidence)
        if raw < min_agent_raw:
            lines.append(f"Skip {d.agent_id}: raw confidence {raw:.3f} < {min_agent_raw:.3f}.")
            continue
        cal = float(
            mia_calibrate_confidence(raw, mode=normalize_learning_mode(exe_mode)).get("calibrated", raw)
        )
        pw = _agent_pwin(
            payload=payload,
            fv_dict=fv_dict,
            signal=d.signal,
            pred_regime=pred_regime_agent,
            exe_mode=exe_mode,
            entry_q_est=entry_q_est_base,
            vol_proxy=vol_proxy,
            regime_uncertain=regime_uncertain,
            agent_id=d.agent_id,
            p_override=p_win_override,
        )
        perf = recent_performance_score(exe_mode, d.agent_id)
        s = 0.4 * _clamp01(cal) + 0.3 * _clamp01(pw) + 0.3 * _clamp01(perf)
        s *= _regime_alignment_multiplier(d.agent_id, ctx.regime_label)
        ranked.append((s, d, pw, raw))
        boost = _regime_alignment_multiplier(d.agent_id, ctx.regime_label)
        lines.append(
            f"  {d.agent_id}: {d.signal} score={s:.3f} (0.4·cal+0.3·pwin+0.3·perf)×regime={boost:.2f} "
            f"raw={raw:.2f} pwin={pw:.2f}."
        )

    ranked.sort(key=lambda x: x[0], reverse=True)

    if not ranked or ranked[0][0] < min_select:
        lines.append(
            f"No strong multi-agent signal (best below {min_select:.2f} or all HOLD/low-conf) -> HOLD."
        )
        return MultiAgentResult(
            signal="HOLD",
            selection_score=0.12,
            winner_p_win=float(p_win_override or 0.5),
            reasoning=lines,
            primary_agent_id="",
            secondary_agent_id=None,
            position_size_factor=0.1,
            agent_grade="C",
            score_proxy=0.0,
            mode=mode,
        )

    primary = ranked[0]
    s1, d1, pw1, raw1 = primary[0], primary[1], primary[2], primary[3]

    if mode == "top2" and len(ranked) >= 2:
        s2, d2, _, raw2 = ranked[1][0], ranked[1][1], ranked[1][2], ranked[1][3]
        if d1.signal == d2.signal:
            wsum = s1 + s2 + 1e-9
            w1, w2 = s1 / wsum, s2 / wsum
            comb_score = w1 * s1 + w2 * s2
            comb_raw = w1 * raw1 + w2 * raw2
            grade, fac = agent_grade_and_size_factor(comb_raw)
            lines.append(
                f"Top-2 blend: {d1.agent_id}+{d2.agent_id} same {d1.signal} "
                f"weights=({w1:.2f},{w2:.2f}) score={comb_score:.3f}."
            )
            return MultiAgentResult(
                signal=d1.signal,
                selection_score=_clamp01(comb_score),
                winner_p_win=_clamp01(0.5 * (pw1 + ranked[1][2])),
                reasoning=lines,
                primary_agent_id=d1.agent_id,
                secondary_agent_id=d2.agent_id,
                position_size_factor=fac,
                agent_grade=grade,
                score_proxy=_clamp01(comb_score * 0.92),
                mode=mode,
            )
        lines.append(
            f"Top-2 disagree ({d1.signal} vs {d2.signal}) -> use best {d1.agent_id}."
        )

    grade, fac = agent_grade_and_size_factor(raw1)
    lines.append(f"Selected {d1.agent_id}: {d1.signal} final score={s1:.3f} grade={grade}.")
    return MultiAgentResult(
        signal=d1.signal,
        selection_score=_clamp01(s1),
        winner_p_win=_clamp01(pw1),
        reasoning=lines + list(d1.reasoning)[:3],
        primary_agent_id=d1.agent_id,
        secondary_agent_id=None,
        position_size_factor=fac,
        agent_grade=grade,
        score_proxy=_clamp01(s1 * 0.92),
        mode=mode,
    )


__all__ = [
    "AGENT_IDS",
    "AgentDecision",
    "MultiAgentResult",
    "StrategyAgentContext",
    "breakout_agent",
    "mean_reversion_agent",
    "momentum_agent",
    "run_multi_agent_stack",
    "trend_agent",
    "agent_grade_and_size_factor",
]
