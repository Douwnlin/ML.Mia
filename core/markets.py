"""What MIA trades: market type, trading hours and costs per symbol."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as clock, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

NEW_YORK = ZoneInfo("America/New_York")
MAX_SYMBOLS = 12


@dataclass(frozen=True)
class MarketType:
    name: str
    bars_per_year: float
    context: str  # broad-market symbol the models use as background
    max_bar_age_days: float  # weekends and holidays leave longer gaps in funds


CRYPTO = MarketType("crypto", 365.0, "BTC-USD", 3.0)
FUND = MarketType("fund", 252.0, "SPY", 7.0)

FUNDS = {
    "SPY": "S&P 500",
    "QQQ": "Nasdaq 100",
    "IWM": "Smaller US companies",
    "GLD": "Gold",
    "SLV": "Silver",
}
CRYPTO_MIX = ("BTC-USD", "ETH-USD", "SOL-USD", "BNB-USD", "XRP-USD")
FIXED_MIX = (*CRYPTO_MIX, *FUNDS)


def plain(symbol: str) -> str:
    return str(symbol or "").strip().upper().replace("/", "-")


def is_fund(symbol: str) -> bool:
    return plain(symbol) in FUNDS


def market_type(symbol: str) -> MarketType:
    return FUND if is_fund(symbol) else CRYPTO


def day_closed_at(symbol: str, day: pd.Timestamp) -> pd.Timestamp:
    """When the daily candle labelled `day` is final (naive UTC). Funds: 16:15 New York."""
    day = pd.Timestamp(day).normalize()
    if not is_fund(symbol):
        return day + pd.Timedelta(days=1)
    local = datetime.combine(day.date(), clock(16, 15), tzinfo=NEW_YORK)
    return pd.Timestamp(local).tz_convert("UTC").tz_localize(None)


def in_trading_hours(symbol: str, now: pd.Timestamp) -> bool:
    """Regular session by the clock. Holidays are caught by `market_open`, which needs fresh prices."""
    if not is_fund(symbol):
        return True
    local = pd.Timestamp(now, tz="UTC").tz_convert(NEW_YORK)
    return local.weekday() < 5 and clock(9, 30) <= local.time() < clock(16, 0)


def market_open(symbol: str, now: pd.Timestamp, last_candle: pd.Timestamp) -> bool:
    """Trade funds only in the session and only on a live price (none arrive on holidays or outages)."""
    if not is_fund(symbol):
        return True
    fresh = pd.Timestamp(now) - pd.Timestamp(last_candle) <= timedelta(minutes=20)
    return in_trading_hours(symbol, now) and fresh
