"""Train, validate and backtest the swing engine from daily candles."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from sklearn.metrics import roc_auc_score

from core.ml.dip_model import build_dip_features, dip_exit, fit_dip_model, predict_dip
from core.ml.edge_model import fit_edge_model
from core.core_holding import decide_core, wanted_share
from core.markets import CRYPTO, CRYPTO_MIX, FUND, FUNDS, MarketType, market_type
from core.ml.risk_model import VOL_HORIZON, fit_vol_model, predict_annual_vol, vol_labels
from core.confidence_check import confidence_gap
from core.swing_engine import (
    BTC,
    MIN_DAILY_BARS,
    CoinInputs,
    closed_daily_bars,
    crypto_room,
    decide_dip,
    decide_swing,
    norm_symbol,
    profit_target,
    signals_for_days,
)

DEFAULT_SYMBOLS = CRYPTO_MIX
# Fees plus slippage per side. Crypto: limit-then-market orders at EU entry-level fees, averaged on
# hourly 2019-2024 data. Funds: low-cost broker including currency conversion.
FILL_COST = {"crypto": 0.0033, "fund": 0.001}
# Walk-forward 2018-2026: the ML risk forecast beat plain volatility for crypto, not for funds.
# Retraining re-checks this and stores the verdict in the model file.
ML_SIZING = {"crypto": True, "fund": False}
TRAIN_COST = {"crypto": 0.0057, "fund": 0.001}
HOLDOUT_DAYS = 365
DIP_PASS = 0.55  # share of winner/loser pairs ranked correctly; 0.50 is chance, and near-chance is not a pass
TRAINING_FUNDS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")
Panel = dict[str, pd.DataFrame]


def load_panel_csv(folder: str | Path) -> Panel:
    """One `<SYMBOL>.csv` per coin (BTC-USD.csv …): date/timestamp, open, high, low, close, volume."""
    out: Panel = {}
    for f in sorted(Path(folder).glob("*.csv")):
        d = pd.read_csv(f)
        d.index = pd.to_datetime(d.iloc[:, 0], utc=True).dt.tz_localize(None)
        out[norm_symbol(f.stem)] = d[["open", "high", "low", "close", "volume"]].astype(float).sort_index()
    return out


def after_last_gap(d: pd.DataFrame, days: int = 5) -> pd.DataFrame:
    """Coinbase did not list XRP from 2021 to 2023. Averages across such a hole mean nothing: start after it."""
    gaps = np.flatnonzero(np.diff(d.index.to_numpy()) > np.timedelta64(days, "D"))
    return d.iloc[gaps[-1] + 1 :] if len(gaps) else d


def fetch_panel(symbols: tuple[str, ...] = DEFAULT_SYMBOLS, since: str = "2017-01-01") -> Panel:
    """Page daily candles from the configured exchange. Coins it does not list are skipped."""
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
        d = closed_daily_bars(d, pd.Timestamp(time.time(), unit="s"))
        d = after_last_gap(d)
        if len(d) >= 300:
            out[sym] = d
    return out


class Study:
    """Features and outcomes for a whole panel, computed once and then cut at any training date."""

    def __init__(self, panel: Panel, cost: float | None = None, kind: MarketType = CRYPTO):
        self.panel, self.kind = panel, kind
        self.cost = TRAIN_COST[kind.name] if cost is None else cost
        self.inputs = {s: CoinInputs(d, panel[kind.context]) for s, d in panel.items()}
        self.vol_y = {s: vol_labels(d) for s, d in panel.items()}
        self.edge = {s: self._edge_outcomes(s) for s in panel}
        self.dips = {s: self._dip_outcomes(s) for s in panel}

    def _edge_outcomes(self, s: str) -> pd.DataFrame:
        """Bought on this trend day and sold when the trend ends: did it win after costs, known when?"""
        d, state = self.panel[s], self.inputs[s].state.to_numpy()
        o, n = d["open"].to_numpy(float), len(d)
        rows, nxt = [], n
        for i in range(n - 2, -1, -1):
            if state[i] == 0:
                nxt = i + 1
            elif nxt < n:
                rows.append((d.index[i], float(o[nxt] * (1 - self.cost) > o[i + 1] * (1 + self.cost)), d.index[nxt]))
        return pd.DataFrame(rows[::-1], columns=["day", "win", "known"]).set_index("day")

    def _dip_outcomes(self, s: str) -> pd.DataFrame:
        """Dip bought at the next open and sold by `dip_exit`: did it win after costs, known when?"""
        d, k_in = self.panel[s], self.inputs[s]
        c, o = d["close"].to_numpy(float), d["open"].to_numpy(float)
        ma10, ma100 = k_in.ma10.to_numpy(), k_in.ma100.to_numpy()
        rows = []
        for t in np.flatnonzero(k_in.dip.to_numpy()):
            for k in range(t + 1, len(d) - 1):
                # Bought on day t+1; judged at the close of day k, sold at the open of day k+1.
                if dip_exit(c[k], ma10[k], ma100[k], k - t) is not None:
                    win = float(o[k + 1] * (1 - self.cost) > o[t + 1] * (1 + self.cost))
                    rows.append((d.index[t], win, d.index[k + 1]))
                    break
        return pd.DataFrame(rows, columns=["day", "win", "known"]).set_index("day")

    def vol_rows(self, until: pd.Timestamp) -> tuple[pd.DataFrame, pd.Series]:
        xs, ys = [], []
        for s, k in self.inputs.items():
            x, y = k.vol_x, self.vol_y[s]
            # A label at day t looks VOL_HORIZON days ahead: drop rows whose answer is after `until`.
            m = x.notna().all(axis=1) & y.notna() & (x.index + pd.Timedelta(days=VOL_HORIZON) < until)
            xs.append(x[m])
            ys.append(y[m])
        return pd.concat(xs), pd.concat(ys)

    @staticmethod
    def _known(x: pd.DataFrame, outcomes: pd.DataFrame, until: pd.Timestamp) -> tuple[pd.DataFrame, pd.Series]:
        o = outcomes[outcomes["known"] < until]
        part = x.loc[o.index]
        ok = part.notna().all(axis=1)
        return part[ok], o["win"][ok]

    def bundle(self, until: pd.Timestamp | None = None) -> dict[str, Any]:
        """Fit all models using only outcomes known before `until`."""
        end = max(d.index[-1] for d in self.panel.values()) + pd.Timedelta(days=1)
        until = end if until is None else pd.Timestamp(until)
        vx, vy = self.vol_rows(until)
        vol = fit_vol_model(vx, vy)
        edge = [self._known(k.edge_x, self.edge[s], until) for s, k in self.inputs.items()]
        dips = []
        for s, k in self.inputs.items():
            ok = k.vol_x.notna().all(axis=1) & (k.vol_x.index < until)
            if not ok.any():
                continue
            v = pd.Series(np.nan, index=k.close.index)
            v[ok] = predict_annual_vol(vol, k.vol_x[ok])
            dips.append(self._known(build_dip_features(k.daily, k.btc, v, k.edge_x), self.dips[s], until))
        ex, ey = (pd.concat([p[i] for p in edge]) for i in (0, 1))
        dx, dy = (pd.concat([p[i] for p in dips]) for i in (0, 1))
        extra = {"dip": fit_dip_model(dx, dy), "dip_rows": int(len(dx))} if len(dx) >= 150 and dy.nunique() == 2 else {}
        return {
            **extra,
            "vol": vol,
            "edge": fit_edge_model(ex, ey, "blend"),
            "edge_base_rate": float(ey.mean()),
            "market": self.kind.name,
            "size_with_ml": ML_SIZING[self.kind.name],
            "symbols": sorted(s for s in self.panel if s not in TRAINING_FUNDS),
            "rows": int(len(vx)),
            "data_end": str((until - pd.Timedelta(days=1)).date()),
            "trained_at": datetime.now(timezone.utc).isoformat(),
        }


def exam(study: Study, until: pd.Timestamp, days: int = HOLDOUT_DAYS) -> dict[str, Any]:
    """
    Would each learned part have helped in the year before `until`, trained only on what came before that year?

    Risk forecast: at least 5% more accurate than plain 30-day volatility. Dip picker: ranks winners above
    losers in at least 55% of pairs; for coins only. A part that fails is switched off until a later exam; the trend rules never depend on it.
    """
    until = pd.Timestamp(until)
    start = until - pd.Timedelta(days=days)
    out: dict[str, Any] = {"from": str(start.date()), "until": str(until.date()), "ml": None, "naive": None}
    out |= {"size_with_ml": False, "dips": 0, "dip_skill": None, "use_dips": True}
    x, y = study.vol_rows(start)
    if study.kind is FUND:
        out["use_dips"] = False  # in 2018-2026 no stock or metal dip ever looked good enough to buy
    if len(x) < 1000:  # too little history for an exam: plain sizes, no dips
        return {**out, "use_dips": False}
    model, losses = fit_vol_model(x, y), []
    for s, k in study.inputs.items():
        z = k.vol_x[(k.vol_x.index >= start) & (k.vol_x.index < until - pd.Timedelta(days=VOL_HORIZON))].dropna()
        real = (np.exp(study.vol_y[s].reindex(z.index)) * 365.0**0.5).dropna()
        z = z.loc[real.index]
        if len(z) >= 60:
            plain = k.trailing_vol.reindex(z.index).to_numpy()
            losses.append((_loss(real.to_numpy(), predict_annual_vol(model, z)), _loss(real.to_numpy(), plain)))
    if losses:
        out["ml"], out["naive"] = (float(np.mean(v)) for v in zip(*losses))
        out["size_with_ml"] = ml_sizing_earned(out)
    old = study.bundle(start) if out["use_dips"] else {}
    if "dip" in old:
        chance, won = [], []
        for s, k in study.inputs.items():
            o = study.dips[s]
            o = o[(o.index >= start) & (o["known"] < until)]
            f = build_dip_features(k.daily, k.btc, k.trailing_vol, k.edge_x).loc[o.index]
            ok = f.notna().all(axis=1)
            if ok.any():
                chance += list(predict_dip(old["dip"], f[ok]))
                won += list(o["win"][ok])
        out["dips"] = len(won)
        if len(won) >= 20 and 0 < sum(won) < len(won):
            out["dip_skill"] = float(roc_auc_score(won, chance))
            out["use_dips"] = out["dip_skill"] >= DIP_PASS
    return out


def graduate(study: Study, until: pd.Timestamp) -> tuple[dict[str, Any], dict[str, Any]]:
    """What MIA trades with after a learning day: models fitted on everything known, minus parts that failed."""
    bundle, result = study.bundle(until), exam(study, until)
    bundle["size_with_ml"] = result["size_with_ml"]
    if not result["use_dips"]:
        bundle.pop("dip", None)
    bundle["exam"] = result
    return bundle, result


def train_bundle(
    panel: Panel, until: pd.Timestamp | None = None, cost: float | None = None, kind: MarketType = CRYPTO
) -> dict[str, Any]:
    return Study(panel, cost, kind).bundle(until)


def fetch_fund_panel(since: str = "2016-01-01") -> Panel:
    """Daily fund candles from the live feed, plus US sector funds that only help training."""
    from data.fund_candles import fetch_bars

    names = [*FUNDS, *TRAINING_FUNDS]
    end = pd.Timestamp(time.time(), unit="s") - pd.Timedelta(minutes=16)
    bars = fetch_bars(names, "1d", pd.Timestamp(since), end)
    return {
        s: closed_daily_bars(d, pd.Timestamp(time.time(), unit="s"), "SPY") for s, d in bars.items() if len(d) >= 300
    }


def _loss(actual: np.ndarray, forecast: np.ndarray) -> float:
    """QLIKE: standard volatility-forecast loss, 0 = perfect."""
    r2 = (actual / forecast) ** 2
    return float(np.mean(r2 - np.log(r2) - 1.0))


def ml_sizing_earned(check: dict[str, Any]) -> bool:
    """A tie goes to the simple method: ML has to be at least 5% more accurate."""
    return check["ml"] < 0.95 * check["naive"]


def validate_vol(
    panel: Panel, start: pd.Timestamp, step: int = 90, end: pd.Timestamp | None = None, kind: MarketType = CRYPTO
) -> dict[str, Any]:
    """Walk-forward ML forecast vs plain 30-day volatility, per coin (lower is better)."""
    end = max(d.index[-1] for d in panel.values()) if end is None else pd.Timestamp(end)
    acc: dict[str, list[pd.DataFrame]] = {s: [] for s in panel}
    study = Study(panel, kind=kind)
    t = pd.Timestamp(start)
    while t <= end:
        model, stop = fit_vol_model(*study.vol_rows(t)), t + pd.Timedelta(days=step)
        for s, d in panel.items():
            x = study.inputs[s].vol_x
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


def luck_range(curve: pd.Series, block: int = 40, runs: int = 3000) -> dict[str, float] | None:
    """
    How different one year can turn out with the same rules: years put together from random 40-day pieces of
    this replay. Needs two years. The future can still be worse than anything in the past.
    """
    r = curve.pct_change().dropna().to_numpy()
    span = (curve.index[-1] - curve.index[0]).days / 365.25
    if span < 2:
        return None
    year = int(round(len(r) / span))
    first = np.random.default_rng(1).integers(0, len(r) - block, (runs, year // block + 1))
    days = r[(first[:, :, None] + np.arange(block)).reshape(runs, -1)[:, :year]]
    end = np.prod(1.0 + days, axis=1) - 1.0
    bad, mid, good = np.quantile(end, [0.05, 0.5, 0.95])
    return {"bad": float(bad), "middle": float(mid), "good": float(good), "losing": float(np.mean(end < 0))}


def backtest(
    panel: Panel,
    start: str,
    end: str,
    runtime_config: dict[str, Any],
    *,
    cost: dict[str, float] | None = None,
    retrain_days: int = 90,
    examined: bool = False,
) -> dict[str, Any]:
    """
    Walk-forward replay of the live decisions: decide on a closed day, fill at that market's next open,
    pay `cost` per side. Models are refitted every `retrain_days` on the past only. Crypto and funds use
    separate models; funds in TRAINING_FUNDS are learned from but never traded. `examined`: learned parts have
    to pass their exam at every refit, as in live trading (slower).
    """
    cost = {**FILL_COST, **(cost or {})}
    traded = [s for s in panel if s not in TRAINING_FUNDS]
    rc = {**runtime_config, "_markets": len(traded)}
    part = float(rc.get("swing_target_fraction", 0.5))
    maker = {"crypto": float(rc.get("exec_maker_fee_rate", 0.0025)), "fund": float(rc.get("fund_fee_rate", 0.001))}
    kind_of = {s: FUND if s in TRAINING_FUNDS else market_type(s) for s in panel}
    fee = {s: cost[kind_of[s].name] for s in traded}
    studies = {
        k.name: Study({s: d for s, d in panel.items() if kind_of[s] is k}, kind=k)
        for k in (CRYPTO, FUND)
        if any(kind_of[s] is k for s in traded)
    }
    days = pd.DatetimeIndex(sorted(set().union(*(panel[s].index for s in traded))))
    days = days[(days >= pd.Timestamp(start)) & (days <= pd.Timestamp(end))]
    bars = {s: panel[s][["open", "high", "close"]].to_dict("index") for s in traded}
    last = {s: panel[s]["close"].reindex(panel[s].index.union(days)).ffill().to_dict() for s in traded}
    ready: dict[tuple[str, pd.Timestamp], Any] = {}
    next_fit = days[0]
    cash, curve, trades, shares = 1.0, [], [], []
    pos: dict[tuple[str, str], dict[str, Any]] = {}
    pending: dict[tuple[str, str], dict[str, Any]] = {}

    def sell(key: tuple[str, str], q: float, px: float, rate: float, day: pd.Timestamp, close_it: bool) -> None:
        nonlocal cash
        p, got = pos[key], q * px * (1.0 - rate)
        cash, p["q"], p["back"] = cash + got, p["q"] - q, p["back"] + got
        if close_it and key[1] == "core":
            pos.pop(key)
        elif close_it:
            trades.append(
                {
                    "symbol": key[0],
                    "kind": key[1],
                    "opened": p["day"],
                    "closed": day,
                    "ret": p["back"] / p["cost"] - 1.0,
                    "confidence": p["confidence"],
                }
            )
            pos.pop(key)

    def worth(day: pd.Timestamp) -> float:
        return sum(p["q"] * float(last[s][day]) for (s, _), p in pos.items())

    def crypto_risk(day: pd.Timestamp) -> float:
        coins = [(p["q"] * float(last[s][day]), p["vol"] or 0.0) for (s, _), p in pos.items() if kind_of[s] is CRYPTO]
        return sum(v * vol for v, vol in coins) / (cash + worth(day))

    def in_core(day: pd.Timestamp) -> float:
        return sum(p["q"] * float(last[s][day]) for (s, kind), p in pos.items() if kind == "core")

    reviewed: dict[str, str] = {}
    fund_vol: dict[str, float | None] = {}
    prev = days[0]
    for n, day in enumerate(days):
        # 1. Orders decided earlier fill at this market's open: sales first, then trends, then dips.
        for key in sorted((k for k in pending if day in bars[k[0]]), key=lambda k: pending[k]["rank"]):
            o, px = pending.pop(key), float(bars[key[0]][day]["open"])
            if o["kind"] != "BUY":
                sell(key, pos[key]["q"] if o["kind"] == "EXIT" else o["q"], px, fee[key[0]], day, o["kind"] == "EXIT")
                continue
            if key[1] == "core":
                spend = min(o["spend"], cash * 0.99)
                if spend > 0:
                    p = pos.setdefault(key, {"q": 0.0, "cost": 0.0, "back": 0.0, "day": day, "vol": o["vol"], "confidence": None, "target": None})
                    cash, p["cost"], p["q"] = cash - spend, p["cost"] + spend, p["q"] + spend * (1.0 - fee[key[0]]) / px
                continue
            busy = worth(prev) - in_core(prev)
            spend = min(o["spend"], float(rc.get("swing_max_exposure", 0.95)) * o["nav"] - busy, cash * 0.99)
            if kind_of[key[0]] is CRYPTO and o["vol"]:
                spend = min(spend, crypto_room(rc, crypto_risk(prev), o["vol"]) * o["nav"])
            if spend < 0.02 * o["nav"]:
                continue
            cash -= spend
            pos[key] = {
                "q": spend * (1.0 - fee[key[0]]) / px,
                "cost": spend,
                "back": 0.0,
                "day": day,
                "vol": o["vol"],
                "confidence": o["confidence"],
                "target": profit_target(px, o["vol"], rc, key[0]) if key[1] == "trend" else None,
            }
        for key, p in list(pos.items()):
            b = bars[key[0]].get(day)
            if b and p["target"] and float(b["high"]) > p["target"] * 1.0005:
                px, p["target"] = max(p["target"], float(b["open"])), None
                sell(key, p["q"] * part, px, maker[kind_of[key[0]].name], day, False)
        if n:
            curve.append((day, cash + worth(day)))
            shares.append(worth(day) / curve[-1][1])
        prev = day
        if n == len(days) - 1:
            break

        # 2. Decide on the candles that closed today.
        if day >= next_fit:
            next_fit = day + pd.Timedelta(days=retrain_days)
            ready.clear()
            for study in studies.values():
                bundle = graduate(study, day)[0] if examined else study.bundle(day)
                for s, k in study.inputs.items():
                    if s not in bars:
                        continue
                    block = k.close.index[(k.close.index >= day) & (k.close.index < next_fit)]
                    block = block[k.close.index.get_indexer(block) >= MIN_DAILY_BARS - 1]
                    ready.update(((s, t), g) for t, g in zip(block, signals_for_days(s, k, block, bundle)))
        nav, dips = cash + worth(day), []
        for s in traded:
            g = ready.get((s, day))
            if g is None:
                continue
            for p in (pos.get((s, "trend")), pos.get((s, "dip"))):
                if p and g.vol:
                    p["vol"] = g.vol
            t, dip = pos.get((s, "trend")), pos.get((s, "dip"))
            close = float(bars[s][day]["close"])
            d = decide_swing(g, rc, t["q"] * close / nav if t else 0.0)
            index = panel[s].index
            held = int(index.searchsorted(day) - index.searchsorted(dip["day"]) + 1) if dip else 0
            j = decide_dip(g, rc, str(dip["day"].date()) if dip else None, held)
            base = {"nav": nav, "vol": d.vol_forecast, "confidence": confidence_gap(d)}
            if d.action == "EXIT":
                pending[(s, "trend")] = {"kind": "EXIT", "rank": (0, 0.0)}
            elif d.action == "TRIM":
                pending[(s, "trend")] = {"kind": "TRIM", "rank": (0, 0.0), "q": t["q"] - d.target_weight * nav / close}
            elif d.action == "BUY":
                pending[(s, "trend")] = {"kind": "BUY", "rank": (1, 0.0), "spend": d.target_weight * nav, **base}
            if j.action == "EXIT":
                pending[(s, "dip")] = {"kind": "EXIT", "rank": (0, 0.0)}
            elif j.action == "BUY":
                dips.append((j, base))
        for s in traded:
            g = ready.get((s, day))
            if g is not None and kind_of[s] is FUND:
                fund_vol[s] = g.vol
        if fund_vol and not any(k[1] == "core" for k in pending):
            buys = [(k[0], o["spend"] / nav, o["vol"]) for k, o in pending.items() if o["kind"] == "BUY"]
            core = {s: p["q"] * float(last[s][day]) / nav for (s, kind), p in pos.items() if kind == "core"}
            busy = (worth(day) - in_core(day)) / nav
            for c in decide_core(rc, fund_vol, core, busy, wanted_share(rc, buys, crypto_risk(day)), reviewed, str(day)[:7]):
                o = {"kind": c.kind, "rank": (3, 0.0) if c.kind == "BUY" else (0, 0.0)}
                if c.kind == "BUY":
                    o.update(spend=c.share * nav, nav=nav, vol=fund_vol[c.symbol])
                elif c.kind == "TRIM":
                    o["q"] = c.share * nav / float(last[c.symbol][day])
                pending[(c.symbol, "core")] = o
        open_dips = sum(k[1] == "dip" and pending.get(k, {}).get("kind") != "EXIT" for k in pos)
        open_dips += sum(k[1] == "dip" and o["kind"] == "BUY" for k, o in pending.items())
        for j, base in sorted(dips, key=lambda x: -(x[0].dip_prob or 0.0)):
            if open_dips < int(rc.get("swing_dip_max_open", 1)):
                open_dips += 1
                pending[(j.symbol, "dip")] = {"kind": "BUY", "rank": (2, 0.0), "spend": j.target_weight * nav, **base}

    c = pd.Series(dict(curve))
    r = c.pct_change().fillna(c.iloc[0] - 1.0)
    years = max((c.index[-1] - days[0]).days / 365.25, 1e-9)
    first = [s for s in traded if panel[s].index[0] <= days[0]]
    hold = pd.concat([pd.Series(last[s]).reindex(days) / float(last[s][days[0]]) for s in first], axis=1).mean(axis=1)

    def dd(x: pd.Series) -> float:
        return float((x / x.cummax().clip(lower=1.0) - 1.0).min())

    return {
        "curve": c,
        "hold": hold,
        "open": sum(k[1] != "core" for k in pos),
        "open_positions": [(s, kind, p["day"]) for (s, kind), p in pos.items() if kind != "core"],
        "invested": float(np.mean(shares)) if shares else 0.0,
        "luck": luck_range(c),
        "trades": trades,
        "total_return": float(c.iloc[-1] - 1.0),
        "annual_return": float(c.iloc[-1] ** (1.0 / years) - 1.0),
        "max_drawdown": dd(c),
        "sharpe": float(r.mean() / r.std() * (len(r) / years) ** 0.5) if r.std() > 0 else 0.0,
        "win_rate": float(np.mean([t["ret"] > 0 for t in trades])) if trades else 0.0,
        "hold_return": float(hold.iloc[-1] - 1.0),
        "hold_max_drawdown": dd(hold),
    }
