"""US fund candles from Alpaca's market data API (free plan is enough). Needs keys in the environment."""

from __future__ import annotations

import os
import threading
import time

import pandas as pd
import requests

from core.markets import FUNDS, in_trading_hours, plain

URL = "https://data.alpaca.markets/v2/stocks/bars"
_FRAMES = {"1m": "1Min", "5m": "5Min", "15m": "15Min", "1h": "1Hour", "1d": "1Day"}
_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]
_cache: dict[str, tuple[float, dict[str, pd.DataFrame]]] = {}
_lock = threading.Lock()


class FundFeedError(RuntimeError):
    pass


def _keys() -> dict[str, str]:
    key, secret = os.getenv("ALPACA_API_KEY"), os.getenv("ALPACA_API_SECRET")
    if not key or not secret:
        raise FundFeedError("stock and metal prices need ALPACA_API_KEY and ALPACA_API_SECRET in .env")
    return {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}


def fetch_bars(symbols: list[str], timeframe: str, start: pd.Timestamp, end: pd.Timestamp | None) -> dict[str, pd.DataFrame]:
    """All requested funds in one call, following result pages. Times are naive UTC."""
    daily = timeframe == "1d"
    params = {
        "symbols": ",".join(symbols),
        "timeframe": _FRAMES[timeframe],
        "start": pd.Timestamp(start).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": 10000,
        # Free plan: full-market data once it is 15 minutes old, live data from the IEX exchange only.
        "feed": "sip" if daily else "iex",
        "adjustment": "all" if daily else "raw",
    }
    if end is not None:
        params["end"] = pd.Timestamp(end).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows: dict[str, list] = {s: [] for s in symbols}
    for _ in range(50):
        res = requests.get(URL, params=params, headers=_keys(), timeout=15)
        if res.status_code != 200:
            raise FundFeedError(f"Alpaca answered {res.status_code}: {res.text[:120]}")
        body = res.json()
        for sym, bars in (body.get("bars") or {}).items():
            rows.setdefault(sym, []).extend([b["t"], b["o"], b["h"], b["l"], b["c"], b["v"]] for b in bars)
        token = body.get("next_page_token")
        if not token:
            break
        params["page_token"] = token
    out = {}
    for sym, data in rows.items():
        df = pd.DataFrame(data, columns=_COLUMNS)
        ts = pd.to_datetime(df["timestamp"], utc=True)
        # Daily candles are stamped midnight New York: keep the trading date itself.
        df["timestamp"] = ts.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize() if daily else ts.dt.tz_localize(None)
        out[sym] = df.astype({c: float for c in _COLUMNS[1:]})
    return out


def _max_age(timeframe: str, now: pd.Timestamp) -> float:
    if timeframe == "1d":
        return 900.0
    return 45.0 if in_trading_hours("SPY", now) else 900.0


def load_fund_ohlcv(symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
    """Every fund shares one cached request, so ten markets do not mean ten calls per poll."""
    sym, now_s = plain(symbol), time.time()
    now = pd.Timestamp(now_s, unit="s")
    with _lock:
        hit = _cache.get(timeframe)
        if hit is None or now_s - hit[0] >= _max_age(timeframe, now):
            daily = timeframe == "1d"
            start = now - pd.Timedelta(days=480 if daily else 6)
            end = now - pd.Timedelta(minutes=16) if daily else None
            hit = (now_s, fetch_bars(list(FUNDS), timeframe, start, end))
            _cache[timeframe] = hit
        df = hit[1].get(sym)
    if df is None or df.empty:
        raise FundFeedError(f"no {timeframe} prices for {sym}")
    return df.tail(int(limit)).reset_index(drop=True)


def clear_cache() -> None:
    with _lock:
        _cache.clear()
