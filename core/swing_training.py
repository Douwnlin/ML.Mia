"""Train, validate and backtest the swing engine from daily candles."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from core.ml.dip_model import build_dip_features, dip_exit, dip_setup, fit_dip_model
from core.ml.edge_model import build_edge_features, fit_edge_model
from core.ml.risk_model import VOL_HORIZON, build_vol_features, fit_vol_model, predict_annual_vol, vol_labels
from core.swing_engine import (
    BTC,
    compute_signals,
    decide_dip,
    decide_swing,
    norm_symbol,
    profit_target,
    trend_scores,
    trend_state,
)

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


def _dip_rows(panel: Panel, vol_model: dict[str, Any], until: pd.Timestamp, cost: float) -> tuple[pd.DataFrame, pd.Series]:
    """Label: dip bought at the next open and sold by `dip_exit` — did it win after costs?"""
    xs, ys = [], []
    for d in panel.values():
        vx = build_vol_features(d, panel[BTC])
        vol = pd.Series(np.nan, index=d.index)
        ok = vx.notna().all(axis=1)
        if not ok.any():
            continue
        vol[ok] = predict_annual_vol(vol_model, vx[ok])
        x = build_dip_features(d, panel[BTC], vol)
        c, o = d["close"].to_numpy(float), d["open"].to_numpy(float)
        ma10, ma100 = d["close"].rolling(10).mean().to_numpy(), d["close"].rolling(100).mean().to_numpy()
        setup = dip_setup(d["close"], trend_state(trend_scores(d["close"]))) & x.notna().all(axis=1)
        idx, win = [], []
        for t in np.flatnonzero(setup.to_numpy()):
            for k in range(t + 1, len(d) - 1):
                # Bought on day t+1; judged at the close of day k, sold at the open of day k+1.
                if dip_exit(c[k], ma10[k], ma100[k], k - t) is not None:
                    if d.index[k + 1] < until:
                        idx.append(t)
                        win.append(float(o[k + 1] * (1 - cost) > o[t + 1] * (1 + cost)))
                    break
        xs.append(x.iloc[idx])
        ys.append(pd.Series(win, index=d.index[idx]))
    return pd.concat(xs), pd.concat(ys)


def train_bundle(panel: Panel, until: pd.Timestamp | None = None, cost: float = 0.0057) -> dict[str, Any]:
    """Fit all models using only outcomes known before `until`."""
    end = max(d.index[-1] for d in panel.values()) + pd.Timedelta(days=1)
    until = end if until is None else pd.Timestamp(until)
    vx, vy = _vol_rows(panel, until)
    ex, ey = _edge_rows(panel, until, cost)
    vol = fit_vol_model(vx, vy)
    dx, dy = _dip_rows(panel, vol, until, cost)
    dips = {"dip": fit_dip_model(dx, dy), "dip_rows": int(len(dx))} if len(dx) >= 150 and dy.nunique() == 2 else {}
    return {
        **dips,
        "vol": vol,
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
    cost: float = 0.0033,
    train_cost: float = 0.0057,
    retrain_days: int = 90,
) -> dict[str, Any]:
    """
    Walk-forward replay of the live decisions: decide on a closed day, fill at the next open, pay `cost`
    per side. Models are refitted every `retrain_days` on the past only. The default cost is what
    limit-then-market orders averaged on hourly 2019-2024 data at EU entry-level fees.
    """
    rc = runtime_config
    days = pd.date_range(start, end, freq="D")
    maker, part = float(rc.get("exec_maker_fee_rate", 0.0025)), float(rc.get("swing_target_fraction", 0.5))
    cash, curve, trades = 1.0, [], []
    pos: dict[tuple[str, str], dict[str, Any]] = {}
    bundle, next_fit = None, days[0]

    def sell(key: tuple[str, str], q: float, px: float, fee: float, day: pd.Timestamp, close_it: bool) -> None:
        nonlocal cash
        p, got = pos[key], q * px * (1.0 - fee)
        cash, p["q"], p["back"] = cash + got, p["q"] - q, p["back"] + got
        if close_it:
            trades.append(
                {"symbol": key[0], "kind": key[1], "opened": p["day"], "closed": day, "ret": p["back"] / p["cost"] - 1.0}
            )
            pos.pop(key)

    def worth(day: pd.Timestamp) -> float:
        return sum(p["q"] * float(panel[s].at[day, "close"]) for (s, _), p in pos.items())

    def buy(key: tuple[str, str], weight: float, vol: float | None, nav: float, day: pd.Timestamp, fill: pd.Timestamp) -> None:
        nonlocal cash
        spend = min(weight * nav, float(rc.get("swing_max_exposure", 0.95)) * nav - worth(day), cash * 0.99)
        if spend < 0.02 * nav:
            return
        px = float(panel[key[0]].at[fill, "open"])
        cash -= spend
        pos[key] = {
            "q": spend * (1.0 - cost) / px,
            "cost": spend,
            "back": 0.0,
            "day": fill,
            "target": profit_target(px, vol, rc) if key[1] == "trend" else None,
        }

    for day in days[:-1]:
        fill = day + pd.Timedelta(days=1)
        if day >= next_fit:
            bundle, next_fit = train_bundle(panel, until=day, cost=train_cost), day + pd.Timedelta(days=retrain_days)
        live = [s for s, d in panel.items() if day in d.index and fill in d.index]
        nav = cash + worth(day)
        btc = panel[BTC].loc[:day].tail(299)
        sig = {s: compute_signals(s, panel[s].loc[:day].tail(299), btc, bundle=bundle, now=fill) for s in live}
        dips = []
        plans = {}
        for s, g in sig.items():
            t, dip = pos.get((s, "trend")), pos.get((s, "dip"))
            close = float(panel[s].at[day, "close"])
            plans[s] = decide_swing(g, rc, t["q"] * close / nav if t else 0.0)
            j = decide_dip(g, rc, str(dip["day"].date()) if dip else None, (fill - dip["day"]).days if dip else 0)
            o = float(panel[s].at[fill, "open"])
            if plans[s].action == "EXIT":
                sell((s, "trend"), t["q"], o, cost, fill, True)
            elif plans[s].action == "TRIM":
                sell((s, "trend"), t["q"] - plans[s].target_weight * nav / close, o, cost, fill, False)
            if j.action == "EXIT":
                sell((s, "dip"), dip["q"], o, cost, fill, True)
            elif j.action == "BUY":
                dips.append(j)
        for s, d in plans.items():
            if d.action == "BUY":
                buy((s, "trend"), d.target_weight, d.vol_forecast, nav, day, fill)
        for j in sorted(dips, key=lambda x: -(x.dip_prob or 0.0)):
            if sum(k[1] == "dip" for k in pos) < int(rc.get("swing_dip_max_open", 1)):
                buy((j.symbol, "dip"), j.target_weight, None, nav, day, fill)
        for key, p in list(pos.items()):
            if p["target"] and float(panel[key[0]].at[fill, "high"]) > p["target"] * 1.0005:
                px = max(p["target"], float(panel[key[0]].at[fill, "open"]))
                p["target"] = None
                sell(key, p["q"] * part, px, maker, fill, False)
        curve.append((fill, cash + worth(fill)))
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
