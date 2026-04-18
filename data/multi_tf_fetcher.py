"""
Multi-timeframe OHLCV fetch with TTL cache — only call sites should pass scanner-sized symbol lists (≤5).
"""

from __future__ import annotations

import threading
import time
from typing import Any

import pandas as pd

from data.candles import load_ohlcv
from core.runtime_health import record_heartbeat, traced

_TTL_SEC = 45.0
_cache: dict[str, tuple[float, dict[str, pd.DataFrame]]] = {}
_lock = threading.Lock()


def _norm_symbol(symbol: str) -> str:
    s = str(symbol).strip()
    return s.replace("-", "/") if "-" in s else s


@traced("fetch_multi_tf")
def fetch_multi_tf(symbol: str, *, limit: int = 100) -> dict[str, pd.DataFrame]:
    """
    Fetch 1m, 5m, 15m OHLCV for one symbol (sequential to respect exchange rate limits).
    Returns keys: \"1m\", \"5m\", \"15m\".
    """
    sym = _norm_symbol(symbol)
    out: dict[str, pd.DataFrame] = {}
    for tf in ("1m", "5m", "15m"):
        out[tf] = load_ohlcv(symbol=sym, timeframe=tf, limit=limit)
    return out


def fetch_multi_tf_cached(symbol: str, *, limit: int = 100, ttl_sec: float = _TTL_SEC) -> dict[str, pd.DataFrame]:
    """Cached multi-TF bundle per symbol (default ~45s)."""
    key = _norm_symbol(symbol)
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit is not None and (now - hit[0]) < ttl_sec:
            # Cache hit skips @traced fetch_multi_tf — refresh health row every poll.
            record_heartbeat("fetch_multi_tf", success=True, latency_ms=0.0)
            return {k: v.copy() for k, v in hit[1].items()}
    raw = fetch_multi_tf(symbol, limit=limit)
    with _lock:
        _cache[key] = (now, {k: v.copy() for k, v in raw.items()})
    return raw


def clear_multi_tf_cache() -> None:
    with _lock:
        _cache.clear()
