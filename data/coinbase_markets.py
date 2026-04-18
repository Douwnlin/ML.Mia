"""Tradable spot pairs from Coinbase via ccxt (same exchange stack as candles / execution)."""

from __future__ import annotations

import logging

import ccxt

logger = logging.getLogger(__name__)

# If ccxt / network fails, still return a usable list so GET /markets never bricks the UI.
_FALLBACK_SPOT_USD = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "XRP-USD",
    "DOGE-USD",
    "ADA-USD",
    "AVAX-USD",
    "LINK-USD",
    "DOT-USD",
    "MATIC-USD",
    "SHIB-USD",
    "LTC-USD",
    "BCH-USD",
    "ATOM-USD",
    "UNI-USD",
    "XLM-USD",
    "NEAR-USD",
    "APT-USD",
    "ARB-USD",
    "OP-USD",
    "INJ-USD",
    "SUI-USD",
    "PEPE-USD",
    "TIA-USD",
    "SEI-USD",
    "WIF-USD",
    "RENDER-USD",
    "FET-USD",
    "FIL-USD",
    "AAVE-USD",
    "ALGO-USD",
]


def _exchange():
    return ccxt.coinbase({"enableRateLimit": True})


def load_markets() -> list[str]:
    """
    Return all active spot symbols (USD, USDC, EUR, GBP, …) as BASE-QUOTE (e.g. BTC-USD).
    Public load_markets does not require API keys.
    """
    try:
        ex = _exchange()
        markets = ex.load_markets()
        out: list[str] = []
        for sym, m in markets.items():
            if not m.get("spot"):
                continue
            if not m.get("active", True):
                continue
            out.append(sym.replace("/", "-"))
        out = sorted(set(out))
        if not out:
            logger.warning("ccxt returned no spot symbols; using fallback list")
            return list(_FALLBACK_SPOT_USD)
        return out
    except Exception as exc:
        logger.warning("ccxt load_markets failed (%s); using fallback list", exc)
        return list(_FALLBACK_SPOT_USD)


def _ticker_pct_change_24h(ticker: dict) -> float:
    """Best-effort 24h percentage change for ranking (ccxt / exchange variance)."""
    p = ticker.get("percentage")
    if p is not None:
        try:
            return float(p)
        except (TypeError, ValueError):
            pass
    last = ticker.get("last")
    if last is None:
        last = ticker.get("close")
    open_ = ticker.get("open")
    if open_ is None:
        open_ = ticker.get("previousClose")
    if last is not None and open_ is not None:
        try:
            lo, la = float(open_), float(last)
            if lo > 0:
                return (la - lo) / lo * 100.0
        except (TypeError, ValueError):
            pass
    return 0.0


def top_performing_spot_markets(limit: int = 200) -> list[str]:
    """
    All active **spot** pairs on Coinbase (USD, USDC, EUR, GBP, …), ranked by **24h % change** (highest first).
    Used for the dashboard asset picker.
    """
    limit = max(1, min(int(limit), 500))
    try:
        ex = _exchange()
        markets = ex.load_markets()
        tickers = ex.fetch_tickers()
        symbols: list[str] = []
        for sym, m in markets.items():
            if not m.get("spot"):
                continue
            if not m.get("active", True):
                continue
            symbols.append(sym.replace("/", "-"))
        symbols = sorted(set(symbols))
        rows: list[tuple[float, str]] = []
        for dash_sym in symbols:
            ccxt_sym = dash_sym.replace("-", "/")
            t = tickers.get(ccxt_sym)
            if not t:
                continue
            pct = _ticker_pct_change_24h(t)
            rows.append((pct, dash_sym))
        rows.sort(key=lambda x: x[0], reverse=True)
        out = [s for _, s in rows[:limit]]
        if out:
            return out
        logger.warning("top_performing_spot_markets: no tickers matched; using alphabetical spot list")
        fallback = load_markets()
        return fallback[:limit]
    except Exception as exc:
        logger.warning("top_performing_spot_markets failed (%s); using fallback slice", exc)
        try:
            return load_markets()[:limit]
        except Exception:
            return list(_FALLBACK_SPOT_USD)[: min(limit, len(_FALLBACK_SPOT_USD))]


def top_performing_usd_markets(limit: int = 50) -> list[str]:
    """
    Active **USD** spot pairs on Coinbase, ranked by **24h percentage change** (highest first).
    Kept for callers that explicitly want USD-only lists.
    """
    limit = max(1, min(int(limit), 100))
    try:
        ex = _exchange()
        markets = ex.load_markets()
        tickers = ex.fetch_tickers()
        symbols: list[str] = []
        for sym, m in markets.items():
            if not m.get("spot"):
                continue
            if not m.get("active", True):
                continue
            dash = sym.replace("/", "-")
            if not dash.endswith("-USD"):
                continue
            symbols.append(dash)
        symbols = sorted(set(symbols))
        rows: list[tuple[float, str]] = []
        for dash_sym in symbols:
            ccxt_sym = dash_sym.replace("-", "/")
            t = tickers.get(ccxt_sym)
            if not t:
                continue
            pct = _ticker_pct_change_24h(t)
            rows.append((pct, dash_sym))
        rows.sort(key=lambda x: x[0], reverse=True)
        out = [s for _, s in rows[:limit]]
        if out:
            return out
        logger.warning("top_performing_usd_markets: no tickers matched; using fallback slice")
        return list(_FALLBACK_SPOT_USD)[:limit]
    except Exception as exc:
        logger.warning("top_performing_usd_markets failed (%s); using fallback slice", exc)
        return list(_FALLBACK_SPOT_USD)[:limit]


def scan_top_liquid_pairs(limit: int = 5) -> list[dict]:
    """
    Rank active spot pairs by 24h quote volume (liquidity proxy).
    Used for auto-picking a small portfolio of the most tradable names.
    """
    limit = max(1, min(int(limit), 50))
    try:
        ex = _exchange()
        markets = ex.load_markets()
        tickers = ex.fetch_tickers()
        symbols: list[str] = []
        for sym, m in markets.items():
            if not m.get("spot"):
                continue
            if not m.get("active", True):
                continue
            symbols.append(sym.replace("/", "-"))
        symbols = sorted(set(symbols))
        rows: list[tuple[float, str]] = []
        for dash_sym in symbols:
            ccxt_sym = dash_sym.replace("-", "/")
            t = tickers.get(ccxt_sym)
            if not t:
                continue
            qv = t.get("quoteVolume")
            if qv is None:
                qv = t.get("quote_volume")
            qv_f = float(qv or 0.0)
            rows.append((qv_f, dash_sym))
        rows.sort(key=lambda x: x[0], reverse=True)
        out: list[dict] = []
        for qv, sym in rows[:limit]:
            out.append({"symbol": sym, "quote_volume_24h": qv})
        return out
    except Exception as exc:
        logger.warning("scan_top_liquid_pairs failed (%s); using fallback order", exc)
        out: list[dict] = []
        for i, sym in enumerate(_FALLBACK_SPOT_USD[:limit]):
            out.append({"symbol": sym, "quote_volume_24h": float(len(_FALLBACK_SPOT_USD) - i)})
        return out
