"""Candles and the latest price for the Chart page: MIA's markets, any US stock, any Coinbase coin."""

from __future__ import annotations

import re
import threading
import time

import pandas as pd
import requests

from core.markets import FUNDS, NEW_YORK, plain

# range: (seconds per candle, candles shown, Coinbase name, Alpaca name, days to look back for stocks)
RANGES = {
    "1H": (60, 60, "1m", "1Min", 6),
    "1D": (300, 288, "5m", "5Min", 6),
    "1W": (3600, 168, "1h", "30Min", 9),
    "3M": (86400, 92, "1d", "1Day", 93),
    "1Y": (86400, 365, "1d", "1Day", 366),
}
_cache: dict[tuple, tuple[float, object]] = {}
_lock = threading.Lock()


class UnknownSymbol(ValueError):
    pass


def kind(symbol: str) -> str:
    s = plain(symbol)
    if s in FUNDS or re.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?", s):
        return "fund"
    if re.fullmatch(r"[A-Z0-9]{2,10}-(USD|USDC|EUR|GBP)", s):
        return "crypto"
    raise UnknownSymbol("Enter a US stock like AAPL or a coin like DOGE-USD.")


def _once(key: tuple, seconds: float, load):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < seconds:
            return hit[1]
    value = load()
    with _lock:
        if len(_cache) > 200:
            _cache.clear()
        _cache[key] = (time.time(), value)
    return value


def _coin(symbol: str, tf: str, step: int, count: int) -> list[list[float]]:
    from execution.exchange import get_exchange

    ex, rows, now = get_exchange(), {}, int(time.time())
    start = (now // step - count + 1) * step
    while start <= now:  # Coinbase answers at most 300 candles at a time
        for r in ex.fetch_ohlcv(symbol.replace("-", "/"), timeframe=tf, since=start * 1000, limit=290):
            rows[r[0] // 1000] = [r[0] // 1000, *map(float, r[1:6])]
        start += 290 * step
    return [rows[t] for t in sorted(rows)][-count:]


def _alpaca(path: str, params: dict) -> dict:
    from data.fund_candles import FundFeedError, _keys

    r = requests.get(f"https://data.alpaca.markets/v2/stocks/{path}", params=params, headers=_keys(), timeout=10)
    if r.status_code in (400, 404, 422):
        raise UnknownSymbol("Alpaca does not know this stock.")
    if r.status_code != 200:
        raise FundFeedError(f"Alpaca answered {r.status_code}")
    return r.json()


def _stock(symbol: str, tf: str, count: int, back: int) -> list[list[float]]:
    now, iso = pd.Timestamp.now(tz="UTC"), "%Y-%m-%dT%H:%M:%SZ"
    edge = now - pd.Timedelta(minutes=16)  # free plan: the whole market up to 16 minutes ago, then the IEX exchange
    spans = [("sip", now - pd.Timedelta(days=back), edge)]
    if tf != "1Day":
        spans.append(("iex", edge.floor("30min"), now))
    rows: dict[int, list[float]] = {}
    for feed, start, end in spans:
        params = {
            "timeframe": tf, "start": start.strftime(iso), "end": end.strftime(iso), "feed": feed, "limit": 10000,
            "adjustment": "all" if tf == "1Day" else "split",
        }  # fmt: skip
        for b in _alpaca(f"{symbol}/bars", params).get("bars") or []:
            t = pd.Timestamp(b["t"])
            if tf == "1Day":
                t = pd.Timestamp(t.tz_convert(NEW_YORK).date(), tz="UTC")
            elif not _session(t):
                continue
            key, new = int(t.timestamp()), [float(b[k]) for k in "ohlcv"]
            old = rows.get(key)
            if old:  # the market-wide candle stops 16 minutes ago: the newer trades finish it
                new = [old[1], max(old[2], new[1]), min(old[3], new[2]), new[3], old[5] + new[4]]
            rows[key] = [key, *new]
    out = [rows[t] for t in sorted(rows)]
    if tf in ("1Min", "5Min"):  # the latest trading day only
        out = [r for r in out if pd.Timestamp(r[0], unit="s").date() == pd.Timestamp(out[-1][0], unit="s").date()]
    return out[-count:]


def _session(t: pd.Timestamp) -> bool:
    n = t.tz_convert(NEW_YORK)
    return n.weekday() < 5 and 570 <= n.hour * 60 + n.minute < 960


def candles(symbol: str, span: str) -> dict:
    s, k = plain(symbol), kind(symbol)
    step, count, coin_tf, stock_tf, back = RANGES[span]
    if k == "fund" and span == "1W":
        step = 1800

    def load() -> dict:
        rows = _coin(s, coin_tf, step, count) if k == "crypto" else _stock(s, stock_tf, count, back)
        if not rows:
            raise UnknownSymbol("No prices found for this name.")
        return {"symbol": s, "kind": k, "step": step, "candles": rows}

    return _once((s, span), 5.0 if step <= 300 else 60.0, load)


def latest(symbol: str) -> dict:
    """The last trade of a stock. Coins reach the window directly from Coinbase."""
    s = plain(symbol)
    if kind(s) != "fund":
        raise UnknownSymbol("Coins are live in the window already.")
    now = pd.Timestamp.now(tz="UTC")

    def load() -> dict:
        t = _alpaca(f"{s}/trades/latest", {"feed": "iex"}).get("trade") or {}
        at = pd.Timestamp(t["t"])
        fresh = _session(now) and now - at < pd.Timedelta(minutes=20)
        return {"price": float(t["p"]), "time": int(at.timestamp()), "session": _session(at), "open": bool(fresh)}

    return _once((s, "last"), 0.9, load)
