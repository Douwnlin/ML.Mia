"""
Unified learning feature vector for P(win), RL policy, and decision-time scoring.

Fixed dimension and fixed column order — do not reorder or resize without bumping
MIA_LEARNING_FEATURE_SCHEMA_VERSION and retraining stored models.
"""

from __future__ import annotations

import json
import math
from typing import Any, Mapping

from quant.feature_vector import build_ml_feature_vector

# Bump when the layout changes (invalidates persisted coef matrices).
MIA_LEARNING_FEATURE_SCHEMA_VERSION = 1
MIA_LEARNING_FEATURE_DIM = 32

# Human-readable order (index = row in this tuple).
FEATURE_ORDER_NAMES: tuple[str, ...] = (
    "rsi_norm",
    "macd_hist_norm",
    "sma_bias_norm",
    "bollinger_position",
    "return_1m_norm",
    "return_5m_norm",
    "return_15m_norm",
    "volatility_norm",
    "regime_trend",
    "regime_range",
    "regime_high_vol",
    "trend_strength_norm",
    "z_score_norm",
    "skewness_norm",
    "kurtosis_norm",
    "max_drawdown_norm",
    "entry_quality",
    "system_stability",
    "drawdown_at_entry",
    "strategy_hash_norm",
    "symbol_hash_norm",
    "trade_grade_ordinal",
    "position_long",
    "position_short",
    "intent_buy",
    "intent_sell",
    "sharpe_norm",
    "ewma_vol_norm",
    "momentum_composite",
    "reserved_29",
    "reserved_30",
    "reserved_31",
)

assert len(FEATURE_ORDER_NAMES) == MIA_LEARNING_FEATURE_DIM

# Keys merged from trade.features_json that must NOT enter the vector (label / path leakage).
_FEATURE_JSON_LEAKAGE_KEYS: frozenset[str] = frozenset(
    {
        "mfe_pct",
        "mae_pct",
        "duration_sec",
        "exit_reason",
        "pnl_at_exit",
        "closed_notional_usd",
        "full_position_close",
        "min_unrealized_pnl_usd",
    }
)


def _clamp01(x: float) -> float:
    if not math.isfinite(x):
        return 0.0
    return float(max(0.0, min(1.0, x)))


def _tanh(x: float, scale: float = 1.0) -> float:
    s = max(float(scale), 1e-9)
    t = math.tanh(float(x) / s)
    return float(max(-1.0, min(1.0, t)))


def _hash_norm(s: str | None) -> float:
    t = str(s or "").strip() or "NA"
    return float((hash(t) % 1001) / 1000.0)


def _grade_ordinal(g: str | None) -> float:
    u = str(g or "C").strip().upper()
    return {"A+": 1.0, "A": 0.88, "B": 0.62, "C": 0.35}.get(u, 0.35)


def _regime_one_hot(reg: str | None) -> tuple[float, float, float]:
    if reg is None:
        return (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)
    s = str(reg).strip()
    if not s or s.lower() in ("null", "none", "unknown", "nan"):
        return (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)
    u = s.upper()
    if "RANGE" in u or u in ("MR", "CHOP"):
        return (0.0, 1.0, 0.0)
    if "HIGH" in u or "VOL" in u:
        return (0.0, 0.0, 1.0)
    return (1.0, 0.0, 0.0)


def _num(x: Any, default: float = 0.0) -> float:
    if x is None:
        return default
    try:
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _get(d: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def normalize_feature_row(raw: list[float] | Any, *, target_dim: int = MIA_LEARNING_FEATURE_DIM) -> list[float] | None:
    """Pad legacy short rows or trim; returns None if unusable."""
    if not isinstance(raw, list):
        return None
    try:
        xs = [float(x) for x in raw if math.isfinite(float(x))]
    except (TypeError, ValueError):
        return None
    if len(xs) == 0:
        return None
    if len(xs) < target_dim:
        xs = xs + [0.0] * (target_dim - len(xs))
    elif len(xs) > target_dim:
        xs = xs[:target_dim]
    return xs


def entry_causal_dict_from_trade(trade: Mapping[str, Any]) -> dict[str, Any]:
    """
    Flat dict of entry-time fields for feature building (no MFE/MAE/PnL leakage).
    Merges trade top-level keys with features_json minus denylisted keys.
    """
    out: dict[str, Any] = {}
    fj = trade.get("features_json")
    parsed: dict[str, Any] = {}
    if isinstance(fj, dict):
        parsed = dict(fj)
    elif isinstance(fj, str):
        try:
            o = json.loads(fj)
            if isinstance(o, dict):
                parsed = o
        except json.JSONDecodeError:
            parsed = {}

    for k, v in parsed.items():
        if k in _FEATURE_JSON_LEAKAGE_KEYS:
            continue
        out[str(k)] = v

    for key in (
        "symbol",
        "strategy",
        "scenario",
        "market_regime",
        "side",
        "trade_grade",
        "entry",
        "entry_quality_score",
    ):
        if key in trade and trade[key] is not None:
            out[key] = trade[key]

    if "rsi" not in out and "RSI" in parsed:
        out["rsi"] = parsed.get("RSI")
    return out


def build_feature_vector(raw: Mapping[str, Any] | None) -> list[float]:
    """
    Build the canonical MIA_LEARNING_FEATURE_DIM vector from a flat-ish dict.

    Recognized keys (all optional):
    - closes: list of prices
    - rsi, macd, macd_signal / macdSignal, sma20, sma50, price,
      bollinger_upper / bollingerUpper, bollinger_lower / bollingerLower
    - regime | predicted_regime | market_regime | scenario
    - symbol, strategy
    - entry_quality_score, system_stability_at_entry, drawdown_at_entry, volatility_proxy
    - trade_grade
    - side: long|short|buy|sell
    - signal_hint: BUY|SELL|WAIT|HOLD
    """
    d = dict(raw or {})

    rsi = _num(_get(d, "rsi", "RSI"), 50.0)
    macd = _num(_get(d, "macd", "MACD"), 0.0)
    macd_sig = _num(_get(d, "macd_signal", "macdSignal", "signal"), 0.0)
    price = _num(_get(d, "price", "entry"), 0.0)
    sma20 = _get(d, "sma20", "SMA20")
    sma50 = _get(d, "sma50", "SMA50")
    bu = _get(d, "bollinger_upper", "bollingerUpper", "bb_upper")
    bl = _get(d, "bollinger_lower", "bollingerLower", "bb_lower")

    regime = _get(d, "regime", "predicted_regime", "market_regime", "scenario")
    sym = str(_get(d, "symbol", default="") or "")
    strat = str(_get(d, "strategy", default="EXTERNAL") or "EXTERNAL")

    eq = _clamp01(_num(_get(d, "entry_quality_score", "entryQuality"), 0.0))
    st = _clamp01(_num(_get(d, "system_stability_at_entry", "system_stability"), 0.5))
    dd_ent = _clamp01(_num(_get(d, "drawdown_at_entry"), 0.0))
    volp = _clamp01(_num(_get(d, "volatility_proxy"), 0.0))

    grade = _grade_ordinal(str(_get(d, "trade_grade", "tradeGrade") or "C"))

    hist = d.get("closes") or d.get("history") or []
    closes: list[float] = []
    if isinstance(hist, list):
        for x in hist:
            v = _num(x)
            if v > 0:
                closes.append(float(v))

    fv = build_ml_feature_vector(closes) if len(closes) >= 15 else None

    ret1 = _num(fv.get("return_1m"), 0.0) if fv else 0.0
    ret5 = _num(fv.get("return_5m"), 0.0) if fv else 0.0
    ret15 = 0.0
    if fv and len(closes) >= 16:
        try:
            from quant.feature_engine import returns_from_closes

            rets = returns_from_closes(closes, log_returns=True)
            if len(rets) >= 15:
                ret15 = float(sum(rets[-15:]))
        except Exception:
            ret15 = 0.0

    voln = _tanh(_num(fv.get("volatility"), 0.0) * 50.0, 1.0) if fv else 0.0
    tsn = _tanh(_num(fv.get("trend_strength"), 0.0), 0.25) if fv else 0.0
    zn = _tanh(_num(fv.get("z_score"), 0.0), 1.5) if fv else 0.0
    skn = _tanh(_num(fv.get("skewness"), 0.0), 2.0) if fv else 0.0
    ktn = _tanh(_num(fv.get("kurtosis"), 0.0), 5.0) if fv else 0.0
    mdd = _clamp01(abs(_num(fv.get("drawdown"), 0.0))) if fv else 0.0
    shn = _num(fv.get("sharpe_norm"), 0.0) if fv else 0.0
    evn = _num(fv.get("ewma_vol_norm"), 0.0) if fv else 0.0
    mom = _tanh(ret5 * 80.0, 1.0) if fv else 0.0

    r0, r1, r2 = _regime_one_hot(str(regime) if regime is not None else None)

    macd_hist = macd - macd_sig
    mhn = _tanh(macd_hist * 10.0, 1.0)

    sma_bias = 0.0
    if (
        sma20 is not None
        and sma50 is not None
        and price > 0
        and _num(sma20, 0.0) > 0
        and _num(sma50, 0.0) > 0
    ):
        sma_bias = (float(sma20) - float(sma50)) / max(price, 1e-9)
    sman = float(max(-1.0, min(1.0, _tanh(sma_bias * 50.0, 1.0))))

    bb_pos = 0.5
    if bu is not None and bl is not None and float(bu) > float(bl) and price > 0:
        bb_pos = (price - float(bl)) / (float(bu) - float(bl))
        bb_pos = _clamp01(bb_pos)

    rsi_n = _clamp01(rsi / 100.0)

    pos_long = 0.0
    pos_short = 0.0
    side = str(_get(d, "side") or "").lower()
    if side in ("long", "buy"):
        pos_long = 1.0
    elif side in ("short", "sell"):
        pos_short = 1.0

    ibuy = 0.0
    isell = 0.0
    hint = str(_get(d, "signal_hint", "proposed_signal") or "").strip().upper()
    if hint in ("BUY", "LONG"):
        ibuy = 1.0
    elif hint in ("SELL", "SHORT"):
        isell = 1.0

    vec: list[float] = [
        rsi_n,
        mhn,
        sman,
        bb_pos,
        _tanh(ret1 * 100.0, 1.0),
        _tanh(ret5 * 40.0, 1.0),
        _tanh(ret15 * 15.0, 1.0),
        voln,
        r0,
        r1,
        r2,
        tsn,
        zn,
        skn,
        ktn,
        mdd,
        eq,
        st,
        dd_ent,
        _hash_norm(strat),
        _hash_norm(sym),
        grade,
        pos_long,
        pos_short,
        ibuy,
        isell,
        shn,
        evn,
        mom,
        0.0,
        0.0,
        0.0,
    ]
    assert len(vec) == MIA_LEARNING_FEATURE_DIM
    return [float(x) for x in vec]


def build_feature_vector_from_closed_trade(trade: Mapping[str, Any]) -> list[float]:
    """Entry-causal features for P(win) / RL training rows (closed trade record)."""
    return build_feature_vector(entry_causal_dict_from_trade(trade))


def build_feature_vector_from_external_payload(
    payload: Mapping[str, Any],
    *,
    signal_hint: str,
    fv_dict: Mapping[str, Any] | None = None,
    predicted_regime: str | None = None,
) -> list[float]:
    """Decision-time vector aligned with HTTP external decision payload."""
    ind = payload.get("indicators") if isinstance(payload.get("indicators"), dict) else {}
    d: dict[str, Any] = {
        "symbol": payload.get("symbol"),
        "price": payload.get("price"),
        "closes": payload.get("closes") or payload.get("history"),
        "signal_hint": signal_hint,
        "predicted_regime": predicted_regime,
    }
    for k in (
        "rsi",
        "macd",
        "macdSignal",
        "sma20",
        "sma50",
        "bollingerUpper",
        "bollingerLower",
    ):
        if k in ind:
            d[k] = ind[k]
    if fv_dict:
        d["volatility_proxy"] = _clamp01(abs(_num(fv_dict.get("volatility"), 0.0)) * 6.0)
        d["regime"] = predicted_regime
    return build_feature_vector(d)


# Agent / UI naming (TypeScript interop)
buildFeatureVector = build_feature_vector
