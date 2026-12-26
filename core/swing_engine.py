"""
Swing engine: slow trend entries, ML-forecast risk sizing. Pure decisions, no I/O.

- Direction: price above its 20 / 50 / 100-day averages (enter when all agree, leave when at most one
  still does).
- Size: `core.ml.risk_model` forecasts volatility; calmer coin → larger position, wilder → smaller.
- `core.ml.edge_model` scores each setup in shadow by default: it is recorded, and only blocks
  entries when `swing_edge_gate` is "veto".

Used by both `pipeline.swing_runner` (paper trading) and `scripts/backtest_swing.py`.
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from core.ml.edge_model import build_edge_features, predict_edge
from core.ml.risk_model import build_vol_features, predict_annual_vol

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parents[1] / "ml" / "swing_model.pkl"
TREND_WINDOWS = (20, 50, 100)
MIN_DAILY_BARS = 160
MAX_BAR_AGE_DAYS = 2.0
BTC = "BTC-USD"


@dataclass
class SwingDecision:
    symbol: str
    action: str  # BUY | HOLD | TRIM | EXIT | WAIT | BLOCK
    reason: str
    trend_on: bool = False
    trend_score: float = 0.0
    vol_forecast: float | None = None
    target_weight: float = 0.0
    edge_prob: float | None = None
    edge_base: float | None = None
    sizing_source: str = ""
    bar_date: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def norm_symbol(symbol: str) -> str:
    return str(symbol or "").strip().upper().replace("/", "-")


def load_swing_model(path: Path | str = MODEL_PATH) -> dict[str, Any] | None:
    """None when missing/unreadable — sizing then falls back to trailing volatility."""
    try:
        bundle = joblib.load(path)
        return bundle if isinstance(bundle, dict) and "vol" in bundle else None
    except Exception as exc:
        logger.warning("swing model unavailable (%s); using trailing volatility", exc)
        return None


def closed_daily_bars(ohlcv: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """Drop the still-forming day so decisions never use an unfinished candle. Index: naive UTC days."""
    df = ohlcv.copy()
    if "timestamp" in df.columns:
        df = df.set_index(pd.to_datetime(df.pop("timestamp")))
    df = df[~df.index.duplicated(keep="last")].sort_index()
    ts = pd.Timestamp(now)
    ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
    return df[df.index + pd.Timedelta(days=1) <= ts]


def trend_scores(close: pd.Series) -> pd.Series:
    c = close.astype(float)
    score = sum((c > c.rolling(n).mean()).astype(float) for n in TREND_WINDOWS) / len(TREND_WINDOWS)
    return score.where(c.rolling(max(TREND_WINDOWS)).mean().notna())


def trend_state(scores: pd.Series) -> pd.Series:
    """1 once all averages agree, until at most one does. The gap avoids churning on noise."""
    state, out = 0, []
    for v in scores:
        if v != v:
            state = 0
        elif v > 0.99:
            state = 1
        elif v < 0.34:
            state = 0
        out.append(state)
    return pd.Series(out, index=scores.index)


def target_weight(annual_vol: float, runtime_config: dict[str, Any]) -> float:
    """Fraction of portfolio so each position carries a similar risk budget."""
    tv = float(runtime_config.get("swing_target_vol", 0.15))
    slots = max(1, int(runtime_config.get("swing_slots", 5)))
    cap = float(runtime_config.get("swing_max_weight", 0.35))
    if not math.isfinite(annual_vol) or annual_vol <= 0:
        return 0.0
    return float(min(cap, tv * 2.0 / slots / annual_vol))


def forecast_volatility(
    daily: pd.DataFrame, btc_daily: pd.DataFrame, bundle: dict[str, Any] | None
) -> tuple[float, str]:
    r = np.log(daily["close"].astype(float)).diff()
    trailing = float(r.tail(30).std() * math.sqrt(365.0))
    if bundle is not None:
        try:
            x = build_vol_features(daily.tail(150), btc_daily.tail(150)).tail(1)
            if bool(x.notna().all(axis=1).iloc[0]):
                v = float(predict_annual_vol(bundle["vol"], x)[0])
                # A forecast far from anything recently seen is a model fault, not information.
                return float(min(max(v, 0.4 * trailing), 2.5 * trailing)), "ml"
        except Exception as exc:
            logger.warning("volatility forecast failed: %s", exc)
    return trailing, "trailing_30d"


def score_edge(
    daily: pd.DataFrame, btc_daily: pd.DataFrame, bundle: dict[str, Any] | None
) -> tuple[float | None, float | None]:
    if bundle is None or "edge" not in bundle:
        return None, None
    try:
        x = build_edge_features(daily, btc_daily).tail(1)
        if not bool(x.notna().all(axis=1).iloc[0]):
            return None, None
        return float(predict_edge(bundle["edge"], x)[0]), float(bundle.get("edge_base_rate", 0.5))
    except Exception as exc:
        logger.warning("edge score failed: %s", exc)
        return None, None


def decide_swing(
    symbol: str,
    daily: pd.DataFrame,
    btc_daily: pd.DataFrame,
    *,
    bundle: dict[str, Any] | None,
    runtime_config: dict[str, Any],
    held_weight: float,
    now: pd.Timestamp,
) -> SwingDecision:
    """held_weight: current position value / portfolio value (0 when flat). Frames: closed days only."""
    sym = norm_symbol(symbol)
    held = held_weight > 0
    idle = "HOLD" if held else "BLOCK"
    if daily is None or len(daily) < MIN_DAILY_BARS or btc_daily is None or len(btc_daily) < MIN_DAILY_BARS:
        return SwingDecision(sym, idle, f"Needs {MIN_DAILY_BARS} days of history")
    ts = pd.Timestamp(now)
    ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
    if (ts - daily.index[-1]) / pd.Timedelta(days=1) > MAX_BAR_AGE_DAYS + 1.0:
        return SwingDecision(sym, idle, "Daily candles are out of date")

    scores = trend_scores(daily["close"])
    d = SwingDecision(
        sym,
        "WAIT",
        "",
        trend_on=bool(trend_state(scores).iloc[-1]),
        trend_score=round(float(scores.iloc[-1]), 3),
        bar_date=str(daily.index[-1].date()),
    )
    vol, d.sizing_source = forecast_volatility(daily, btc_daily, bundle)
    d.vol_forecast = round(vol, 4) if math.isfinite(vol) else None
    d.target_weight = round(target_weight(vol, runtime_config), 4)
    d.edge_prob, d.edge_base = score_edge(daily, btc_daily, bundle)
    n_up = int(round(d.trend_score * len(TREND_WINDOWS)))
    trend_txt = f"above {n_up} of {len(TREND_WINDOWS)} trend averages"

    if held and not d.trend_on:
        d.action, d.reason = "EXIT", f"Trend ended ({trend_txt})"
    elif held and held_weight > float(runtime_config.get("swing_trim_ratio", 1.25)) * d.target_weight > 0:
        d.action = "TRIM"
        d.reason = f"Risk up: {held_weight:.1%} held, {d.target_weight:.1%} target (forecast vol {vol:.0%})"
    elif held:
        d.action, d.reason = "HOLD", f"Trend intact ({trend_txt})"
    elif not d.trend_on:
        d.reason = f"No trend ({trend_txt})"
    elif d.target_weight <= 0:
        d.action, d.reason = "BLOCK", "No volatility estimate"
    elif bundle is not None and sym not in set(bundle.get("symbols") or [sym]):
        d.action, d.reason = "BLOCK", "Coin not covered by the validated model"
    elif (
        str(runtime_config.get("swing_edge_gate", "shadow")) == "veto"
        and d.edge_prob is not None
        and d.edge_prob < float(d.edge_base or 0.0)
    ):
        d.action, d.reason = "BLOCK", f"ML edge {d.edge_prob:.2f} below base rate {d.edge_base:.2f}"
    else:
        d.action = "BUY"
        d.reason = f"Uptrend ({trend_txt}), forecast vol {vol:.0%} → {d.target_weight:.1%} of portfolio"
    return d
