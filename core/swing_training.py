"""Train, validate and backtest the swing engine from daily candles."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from core.ml.edge_model import build_edge_features, fit_edge_model
from core.ml.risk_model import VOL_HORIZON, build_vol_features, fit_vol_model, predict_annual_vol, vol_labels
from core.swing_engine import BTC, decide_swing, norm_symbol, trend_scores, trend_state

DEFAULT_SYMBOLS = ("BTC-USD", "ETH-USD", "SOL-USD", "BNB-USD", "XRP-USD")
HOLDOUT_DAYS = 365
Panel = dict[str, pd.DataFrame]


def load_panel_csv(folder: str | Path) -> Panel:
    """One `<SYMBOL>.csv` per coin (BTC-USD.csv …): date/timestamp, open, high, low, close, volume."""
    out: Panel = {}
    for f in sorted(Path(folder).glob("*.csv")):
        d = pd.read_csv(f)
        d.index = pd.to_datetime(d.iloc[:, 0], utc=True).dt.tz_localize(None)
        out[norm_symbol(f.stem)] = d[["open", "high", "low", "close", "volume"]].astype(float).sort_index()
    return out


def fetch_panel(symbols: tuple[str, ...] = DEFAULT_SYMBOLS, since: str = "2017-01-01") -> Panel:
    """Page daily candles from the configured exchange. Coins it does not list are skipped."""
    from core.swing_engine import closed_daily_bars
    from execution.exchange import get_exchange

    ex, day, out = get_exchange(), 86_400_000, {}
    for sym in symbols:
        cursor, rows = int(pd.Timestamp(since, tz="UTC").timestamp() * 1000), []
        try:
            while cursor < time.time() * 1000:
                page = ex.fetch_ohlcv(sym.replace("-", "/"), timeframe="1d", since=cursor, limit=300)
                rows += page
                cursor = max(cursor + 300 * day, page[-1][0] + day if page else 0)
        except Exception as exc:
            print(f"{sym}: skipped ({exc})")
            continue
        d = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
        d["timestamp"] = pd.to_datetime(d["timestamp"], unit="ms")
        if len(d) >= 300:
            out[sym] = closed_daily_bars(d, pd.Timestamp(time.time(), unit="s"))
    return out


def _vol_rows(panel: Panel, until: pd.Timestamp) -> tuple[pd.DataFrame, pd.Series]:
    xs, ys = [], []
    for d in panel.values():
        x, y = build_vol_features(d, panel[BTC]), vol_labels(d)
        # A label at day t looks VOL_HORIZON days ahead: drop rows whose answer is after `until`.
        m = x.notna().all(axis=1) & y.notna() & (x.index + pd.Timedelta(days=VOL_HORIZON) < until)
        xs.append(x[m])
        ys.append(y[m])
    return pd.concat(xs), pd.concat(ys)


def _edge_rows(panel: Panel, until: pd.Timestamp, cost: float) -> tuple[pd.DataFrame, pd.Series]:
    """Label: bought on this trend day and sold when the trend ends, did it win after costs?"""
    xs, ys = [], []
    for d in panel.values():
        state = trend_state(trend_scores(d["close"])).to_numpy()
        o, n = d["open"].to_numpy(float), len(d)
        win, exit_i, nxt = np.full(n, np.nan), np.full(n, -1), n
        for i in range(n - 2, -1, -1):
            if state[i] == 0:
                nxt = i + 1
            elif nxt < n:
                win[i], exit_i[i] = float(o[nxt] * (1 - cost) > o[i + 1] * (1 + cost)), nxt
        x = build_edge_features(d, panel[BTC])
        known = np.array([k >= 0 and d.index[k] < until for k in exit_i])
        m = x.notna().all(axis=1).to_numpy() & np.isfinite(win) & known
        xs.append(x[m])
        ys.append(pd.Series(win, index=d.index)[m])
    return pd.concat(xs), pd.concat(ys)


def train_bundle(panel: Panel, until: pd.Timestamp | None = None, cost: float = 0.0057) -> dict[str, Any]:
    """Fit both models using only outcomes known before `until`."""
    end = max(d.index[-1] for d in panel.values()) + pd.Timedelta(days=1)
    until = end if until is None else pd.Timestamp(until)
    vx, vy = _vol_rows(panel, until)
    ex, ey = _edge_rows(panel, until, cost)
    return {
        "vol": fit_vol_model(vx, vy),
        "edge": fit_edge_model(ex, ey, "blend"),
        "edge_base_rate": float(ey.mean()),
        "symbols": sorted(panel),
        "rows": int(len(vx)),
        "data_end": str((until - pd.Timedelta(days=1)).date()),
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }


def _loss(actual: np.ndarray, forecast: np.ndarray) -> float:
    """QLIKE: standard volatility-forecast loss, 0 = perfect."""
    r2 = (actual / forecast) ** 2
    return float(np.mean(r2 - np.log(r2) - 1.0))


def validate_vol(panel: Panel, start: pd.Timestamp, step: int = 90, end: pd.Timestamp | None = None) -> dict[str, Any]:
    """Walk-forward ML forecast vs plain 30-day volatility, per coin (lower is better)."""
    end = max(d.index[-1] for d in panel.values()) if end is None else pd.Timestamp(end)
    acc: dict[str, list[pd.DataFrame]] = {s: [] for s in panel}
    t = pd.Timestamp(start)
    while t <= end:
        model, stop = fit_vol_model(*_vol_rows(panel, t)), t + pd.Timedelta(days=step)
        for s, d in panel.items():
            x = build_vol_features(d, panel[BTC])
            x = x[(x.index >= t) & (x.index < stop) & (x.index <= end)].dropna()
            if x.empty:
                continue
            naive = np.log(d["close"]).diff().rolling(30).std() * 365.0**0.5
            acc[s].append(
                pd.DataFrame(
                    {
                        "ml": predict_annual_vol(model, x),
                        "naive": naive.reindex(x.index),
                        "actual": np.exp(vol_labels(d).reindex(x.index)) * 365.0**0.5,
                    },
                    index=x.index,
                )
            )
        t = stop
    per = {}
    for s, parts in acc.items():
        z = pd.concat(parts).dropna() if parts else pd.DataFrame()
        if len(z):
            a = z["actual"].to_numpy()
            per[s] = {"ml": _loss(a, z["ml"].to_numpy()), "naive": _loss(a, z["naive"].to_numpy())}
    avg = {k: float(np.mean([v[k] for v in per.values()])) for k in ("ml", "naive")}
    return {"per_symbol": per, **avg, "ml_better": avg["ml"] < avg["naive"]}


def backtest(
    panel: Panel,
    start: str,
    end: str,
    runtime_config: dict[str, Any],
    *,
    cost: float = 0.0057,
    retrain_days: int = 90,
    use_ml: bool = True,
) -> dict[str, Any]:
    """
    Walk-forward replay of `decide_swing`: decide on a closed day, fill at the next open, pay `cost`
    per side. Models are refitted every `retrain_days` on the past only.
    """
    days = pd.date_range(start, end, freq="D")
    cash, pos, curve, trades = 1.0, {}, [], []
    bundle, next_fit = None, days[0]
    for day in days[:-1]:
        fill_day = day + pd.Timedelta(days=1)
        if use_ml and day >= next_fit:
            bundle, next_fit = train_bundle(panel, until=day, cost=cost), day + pd.Timedelta(days=retrain_days)
        live = [s for s, d in panel.items() if day in d.index and fill_day in d.index]
        nav = cash + sum(p["q"] * float(panel[s].at[day, "close"]) for s, p in pos.items())
        btc = panel[BTC].loc[:day].tail(299)
        ds = {
            s: decide_swing(
                s,
                panel[s].loc[:day].tail(299),
                btc,
                bundle=bundle,
                runtime_config=runtime_config,
                held_weight=pos[s]["q"] * float(panel[s].at[day, "close"]) / nav if s in pos else 0.0,
                now=fill_day,
            )
            for s in live
        }
        for s, d in ds.items():
            if d.action not in ("EXIT", "TRIM"):
                continue
            p, px, close = pos[s], float(panel[s].at[fill_day, "open"]), float(panel[s].at[day, "close"])
            q = p["q"] if d.action == "EXIT" else p["q"] - d.target_weight * nav / close
            got = q * px * (1.0 - cost)
            cash, p["q"], p["back"] = cash + got, p["q"] - q, p["back"] + got
            if d.action == "EXIT":
                trades.append({"symbol": s, "opened": p["day"], "closed": fill_day, "ret": p["back"] / p["cost"] - 1.0})
                pos.pop(s)
        for s, d in ds.items():
            if d.action != "BUY":
                continue
            held = sum(p["q"] * float(panel[k].at[day, "close"]) for k, p in pos.items())
            room = float(runtime_config.get("swing_max_exposure", 0.95)) * nav - held
            spend = min(d.target_weight * nav, room, cash * 0.99)
            if spend < 0.03 * nav:
                continue
            cash -= spend
            q = spend * (1.0 - cost) / float(panel[s].at[fill_day, "open"])
            pos[s] = {"q": q, "cost": spend, "back": 0.0, "day": fill_day}
        curve.append((fill_day, cash + sum(p["q"] * float(panel[s].at[fill_day, "close"]) for s, p in pos.items())))
    c = pd.Series(dict(curve))
    r = c.pct_change().fillna(c.iloc[0] - 1.0)
    hold = pd.concat(
        [panel[s]["close"].loc[start:end] / float(panel[s].at[days[0], "close"]) for s in panel if days[0] in panel[s].index],
        axis=1,
    ).mean(axis=1)

    def dd(x: pd.Series) -> float:
        return float((x / x.cummax().clip(lower=1.0) - 1.0).min())

    return {
        "curve": c,
        "trades": trades,
        "total_return": float(c.iloc[-1] - 1.0),
        "annual_return": float(c.iloc[-1] ** (365.0 / len(c)) - 1.0),
        "max_drawdown": dd(c),
        "sharpe": float(r.mean() / r.std() * 365.0**0.5) if r.std() > 0 else 0.0,
        "win_rate": float(np.mean([t["ret"] > 0 for t in trades])) if trades else 0.0,
        "hold_return": float(hold.iloc[-1] - 1.0),
        "hold_max_drawdown": dd(hold),
    }
