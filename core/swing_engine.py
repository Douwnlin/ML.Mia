"""
Swing engine: slow trend entries, ML-forecast risk sizing. Pure decisions, no I/O.

- Direction: price above its 20 / 50 / 100-day averages (enter when all agree, leave when at most one
  still does).
- Size: `core.ml.risk_model` forecasts volatility; calmer market → larger position, wilder → smaller.
  Markets where the forecast does not beat plain 30-day volatility use the plain figure.
- Profile "steady" (default) adds two things that raise the win rate: half of each trend position is
  sold at a profit target, and `core.ml.dip_model` picks short pullbacks to buy. "trend" is trend only.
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

from core.ml.dip_model import build_dip_features, dip_exit, dip_setup, predict_dip
from core.ml.edge_model import build_edge_features, predict_edge
from core.markets import day_closed_at, market_type, plain
from core.ml.risk_model import build_vol_features, predict_annual_vol

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parents[1] / "ml" / "swing_model.pkl"
FUND_MODEL_PATH = MODEL_PATH.with_name("swing_model_funds.pkl")
TREND_WINDOWS = (20, 50, 100)
MIN_DAILY_BARS = 160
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
    dip_prob: float | None = None
    trend_gap: float | None = None  # price vs its highest trend average; above 0 = a trend trade is on
    trend_line: float | None = None  # that highest average as a price

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def norm_symbol(symbol: str) -> str:
    return plain(symbol)


def load_swing_model(path: Path | str = MODEL_PATH) -> dict[str, Any] | None:
    """None when missing/unreadable — sizing then falls back to trailing volatility."""
    try:
        bundle = joblib.load(path)
        return bundle if isinstance(bundle, dict) and "vol" in bundle else None
    except Exception as exc:
        logger.warning("swing model unavailable (%s); using trailing volatility", exc)
        return None


def closed_daily_bars(ohlcv: pd.DataFrame, now: pd.Timestamp, symbol: str = BTC) -> pd.DataFrame:
    """Drop the still-forming day so decisions never use an unfinished candle. Index: naive UTC days."""
    df = ohlcv.copy()
    if "timestamp" in df.columns:
        df = df.set_index(pd.to_datetime(df.pop("timestamp")))
    df = df[~df.index.duplicated(keep="last")].sort_index()
    px = df[["high", "low", "close"]].astype(float)
    df = df[(px > 0).all(axis=1) & np.isfinite(px).all(axis=1)]
    ts = pd.Timestamp(now)
    ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
    n = len(df)
    while n and day_closed_at(symbol, df.index[n - 1]) > ts:
        n -= 1
    return df.iloc[:n]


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
    slots = int(runtime_config.get("swing_slots", 0)) or max(5, int(runtime_config.get("_markets", 5)))
    cap = float(runtime_config.get("swing_max_weight", 0.35))
    if not math.isfinite(annual_vol) or annual_vol <= 0:
        return 0.0
    return float(min(cap, tv * 2.0 / slots / annual_vol))


def crypto_room(runtime_config: dict[str, Any], held_risk: float, annual_vol: float) -> float:
    """
    Largest extra portfolio share for one more coin. Coins fall together, so their risks (share x volatility)
    are added up as if they were one position.
    """
    cap = float(runtime_config.get("swing_crypto_risk", 0.0))
    return 1.0 if cap <= 0 else max(0.0, cap - held_risk) / annual_vol


@dataclass
class Signals:
    """Everything the decisions need for one coin on one closed day. Safe to cache for that day."""

    symbol: str
    problem: str = ""
    bar_date: str = ""
    trend_on: bool = False
    trend_score: float = 0.0
    vol: float = float("nan")
    sizing_source: str = ""
    edge_prob: float | None = None
    edge_base: float | None = None
    close: float = 0.0
    ma10: float = 0.0
    ma100: float = 0.0
    dip: bool = False
    dip_prob: float | None = None
    covered: bool = True
    bars_per_year: float = 365.0
    trend_gap: float | None = None
    trend_line: float | None = None


class CoinInputs:
    """Model inputs for every day of one coin, computed once. All columns look backwards only."""

    def __init__(self, daily: pd.DataFrame, btc_daily: pd.DataFrame):
        c = daily["close"].astype(float)
        self.daily, self.btc = daily, btc_daily
        self.close = c
        self.scores = trend_scores(c)
        self.state = trend_state(self.scores)
        tops = pd.concat([c.rolling(n).mean() for n in TREND_WINDOWS], axis=1).max(axis=1, skipna=False)
        self.trend_line = tops
        self.trend_gap = c / tops - 1.0
        self.ma10, self.ma100 = c.rolling(10).mean(), c.rolling(100).mean()
        self.dip = dip_setup(c, self.state)
        self.trailing_vol = np.log(c).diff().rolling(30).std() * math.sqrt(365.0)
        self.vol_x = build_vol_features(daily, btc_daily)
        self.edge_x = build_edge_features(daily, btc_daily)


def _predict_where(x: pd.DataFrame, rows: pd.Index, fn: Any) -> pd.Series:
    """Predict the complete rows only; NaN elsewhere."""
    part = x.loc[rows]
    ok = part.notna().all(axis=1)
    out = pd.Series(np.nan, index=rows, dtype=float)
    if ok.any():
        out[ok] = fn(part[ok])
    return out


def signals_for_days(
    symbol: str, inputs: CoinInputs, rows: pd.Index, bundle: dict[str, Any] | None
) -> list[Signals]:
    """One `Signals` per day in `rows`. The live loop asks for one day, the backtest for many."""
    sym = norm_symbol(symbol)
    trailing = inputs.trailing_vol.loc[rows]
    # Models work in 365-day terms; `scale` turns that into a true annual figure for funds.
    kind = market_type(sym)
    scale = math.sqrt(kind.bars_per_year / 365.0)
    model_vol = trailing
    vol, source = trailing.copy(), pd.Series("trailing_30d", index=rows, dtype=object)
    edge = dip = pd.Series(np.nan, index=rows, dtype=float)
    if bundle is not None:
        try:
            ml = _predict_where(inputs.vol_x, rows, lambda x: predict_annual_vol(bundle["vol"], x))
            # A forecast far from anything recently seen is a model fault, not information.
            ml = ml.clip(0.4 * trailing, 2.5 * trailing)
            model_vol = ml.fillna(trailing)
            # Each retrain decides whether the ML forecast has earned the right to set sizes.
            if bundle.get("size_with_ml", True):
                good = ml.notna()
                vol[good], source[good] = ml[good], "ml"
        except Exception as exc:
            logger.warning("volatility forecast failed: %s", exc)
        if "edge" in bundle:
            try:
                edge = _predict_where(inputs.edge_x, rows, lambda x: predict_edge(bundle["edge"], x))
            except Exception as exc:
                logger.warning("edge score failed: %s", exc)
        dip_rows = rows[inputs.dip.loc[rows].to_numpy(bool)]
        if "dip" in bundle and len(dip_rows):
            try:
                full_vol = pd.Series(np.nan, index=inputs.close.index)
                full_vol[rows] = model_vol
                x = build_dip_features(inputs.daily, inputs.btc, full_vol, inputs.edge_x)
                dip = _predict_where(x, dip_rows, lambda z: predict_dip(bundle["dip"], z)).reindex(rows)
            except Exception as exc:
                logger.warning("dip score failed: %s", exc)
    base = None if bundle is None else float(bundle.get("edge_base_rate", 0.5))
    covered = bundle is None or sym in set(bundle.get("symbols") or [sym])
    out = []
    for i, day in enumerate(rows):
        e, p = float(edge.iloc[i]), float(dip.iloc[i])
        out.append(
            Signals(
                sym,
                bar_date=str(day.date()),
                trend_on=bool(inputs.state.at[day]),
                trend_score=round(float(inputs.scores.at[day]), 3),
                vol=float(vol.iloc[i]) * scale,
                sizing_source=str(source.iloc[i]),
                edge_prob=e if math.isfinite(e) else None,
                edge_base=base if math.isfinite(e) else None,
                close=float(inputs.close.at[day]),
                ma10=float(inputs.ma10.at[day]),
                ma100=float(inputs.ma100.at[day]),
                dip=bool(inputs.dip.at[day]),
                dip_prob=round(p, 4) if math.isfinite(p) else None,
                covered=covered,
                bars_per_year=kind.bars_per_year,
                trend_gap=round(float(inputs.trend_gap.at[day]), 5),
                trend_line=float(inputs.trend_line.at[day]),
            )
        )
    return out


def compute_signals(
    symbol: str,
    daily: pd.DataFrame | None,
    btc_daily: pd.DataFrame | None,
    *,
    bundle: dict[str, Any] | None,
    now: pd.Timestamp,
) -> Signals:
    """Signals for the latest closed day. Frames: closed days only."""
    sym = norm_symbol(symbol)
    if daily is None or len(daily) < MIN_DAILY_BARS or btc_daily is None or len(btc_daily) < MIN_DAILY_BARS:
        return Signals(sym, problem=f"Needs {MIN_DAILY_BARS} days of history")
    ts = pd.Timestamp(now)
    ts = ts.tz_convert("UTC").tz_localize(None) if ts.tzinfo else ts
    if (ts - daily.index[-1]) / pd.Timedelta(days=1) > market_type(sym).max_bar_age_days:
        return Signals(sym, problem="Daily candles are out of date")
    return signals_for_days(sym, CoinInputs(daily, btc_daily), daily.index[-1:], bundle)[0]


def _base_decision(sig: Signals, runtime_config: dict[str, Any], held: bool) -> SwingDecision:
    if sig.problem:
        return SwingDecision(sig.symbol, "HOLD" if held else "BLOCK", sig.problem)
    return SwingDecision(
        sig.symbol,
        "WAIT",
        "",
        trend_on=sig.trend_on,
        trend_score=sig.trend_score,
        vol_forecast=round(sig.vol, 4) if math.isfinite(sig.vol) else None,
        target_weight=round(target_weight(sig.vol, runtime_config), 4),
        edge_prob=sig.edge_prob,
        edge_base=sig.edge_base,
        sizing_source=sig.sizing_source,
        bar_date=sig.bar_date,
        dip_prob=sig.dip_prob,
        trend_gap=sig.trend_gap,
        trend_line=sig.trend_line,
    )


def decide_swing(sig: Signals, runtime_config: dict[str, Any], held_weight: float) -> SwingDecision:
    """Trend position. held_weight: its value / portfolio value (0 when flat)."""
    held = held_weight > 0
    d = _base_decision(sig, runtime_config, held)
    if sig.problem:
        return d
    n_up = int(round(d.trend_score * len(TREND_WINDOWS)))
    trend_txt = f"above {n_up} of {len(TREND_WINDOWS)} trend averages"

    if held and not d.trend_on:
        d.action, d.reason = "EXIT", f"Trend ended ({trend_txt})"
    elif held and held_weight > float(runtime_config.get("swing_trim_ratio", 1.25)) * d.target_weight > 0:
        d.action = "TRIM"
        d.reason = f"Risk up: {held_weight:.1%} held, {d.target_weight:.1%} target (forecast vol {sig.vol:.0%})"
    elif held:
        d.action, d.reason = "HOLD", f"Trend intact ({trend_txt})"
    elif not d.trend_on:
        d.reason = f"No trend ({trend_txt})"
    elif d.target_weight <= 0:
        d.action, d.reason = "BLOCK", "No volatility estimate"
    elif not sig.covered:
        d.action, d.reason = "BLOCK", "Coin not covered by the validated model"
    elif (
        str(runtime_config.get("swing_edge_gate", "shadow")) == "veto"
        and d.edge_prob is not None
        and d.edge_prob < float(d.edge_base or 0.0)
    ):
        d.action, d.reason = "BLOCK", f"ML edge {d.edge_prob:.2f} below base rate {d.edge_base:.2f}"
    else:
        d.action = "BUY"
        d.reason = f"Uptrend ({trend_txt}), forecast vol {sig.vol:.0%} → {d.target_weight:.1%} of portfolio"
    return d


def decide_dip(sig: Signals, runtime_config: dict[str, Any], opened: str | None, days_held: int = 0) -> SwingDecision:
    """Dip position. `opened`: ISO date of the buy, None when flat."""
    d = _base_decision(sig, runtime_config, opened is not None)
    if sig.problem:
        return d
    if opened is not None:
        # Judge a dip only on days that closed after it was bought.
        why = dip_exit(sig.close, sig.ma10, sig.ma100, days_held) if sig.bar_date >= opened else None
        d.action, d.reason = ("EXIT", why) if why else ("HOLD", "Waiting for the bounce")
        return d
    need = float(runtime_config.get("swing_dip_min_prob", 0.75))
    if str(runtime_config.get("swing_profile", "steady")) != "steady" or not sig.dip:
        d.reason = "No dip setup"
    elif sig.dip_prob is None or not sig.covered or d.target_weight <= 0:
        d.action, d.reason = "BLOCK", "Dip not scored by the model"
    elif sig.dip_prob < need:
        d.action, d.reason = "BLOCK", f"Dip win chance {sig.dip_prob:.0%} below {need:.0%}"
    else:
        d.action = "BUY"
        d.reason = f"Dip in uptrend, ML win chance {sig.dip_prob:.0%} → {d.target_weight:.1%} of portfolio"
    return d


def profit_target(
    price: float, annual_vol: float | None, runtime_config: dict[str, Any], symbol: str = BTC
) -> float | None:
    """Price where part of a trend position is sold; further away for wilder coins."""
    k = float(runtime_config.get("swing_target_moves", 0.75))
    if str(runtime_config.get("swing_profile", "steady")) != "steady" or k <= 0 or not annual_vol:
        return None
    return float(price) * (1.0 + k * float(annual_vol) * math.sqrt(20.0 / market_type(symbol).bars_per_year))
