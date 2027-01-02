"""
The core: a fixed part of the SIM account that simply stays invested in the funds, spread by risk.

Trades come first. The core is bought with idle cash, looked at once a month, and gives money back at once when
trades need it. It is not a trade: win rate, 10-trade check and trial count only real trades.
The replay and the trading loop both decide here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.markets import is_fund

BAND = 0.25  # the monthly look changes a fund only if it is this far from its target
SPARE = 0.01  # sell slightly more than needed, so small moves do not cause another sale
SMALL = 0.005  # a rest below this share of the account is sold completely


@dataclass
class CoreOrder:
    symbol: str
    kind: str  # BUY, TRIM, EXIT
    share: float  # of the whole account: to buy or to sell
    reason: str
    now: bool = False  # trades wait for this money


def wanted_share(rc: dict[str, Any], buys: list[tuple[str, float, float | None]], crypto_risk: float) -> float:
    """Account share that new trend trades (symbol, target share, volatility) can really use within the crypto limit."""
    cap = float(rc.get("swing_crypto_risk", 0.0))
    left, total = cap - crypto_risk, 0.0
    for symbol, weight, vol in buys:
        if cap > 0 and vol and not is_fund(symbol):
            weight = min(weight, max(0.0, left) / vol)
            if weight < 0.02:
                continue
            left -= weight * vol
        total += weight
    return total


def decide_core(
    rc: dict[str, Any],
    vols: dict[str, float | None],
    held: dict[str, float],
    trades: float,
    wanted: float,
    reviewed: dict[str, str],
    month: str,
) -> list[CoreOrder]:
    """
    vols: yearly volatility per fund; held: core share per fund; trades: share in trades; wanted: share new trades
    need now; reviewed: month of the last look per fund (updated here).
    """
    full, top = float(rc.get("swing_core_share", 0.0)), float(rc.get("swing_max_exposure", 0.95))
    have = sum(held.values())
    over = have if full <= 0 else have - max(0.0, top - min(trades + wanted, top))
    if have > 0 and (full <= 0 or over > SMALL):
        part = min(1.0, (over + SPARE) / have)
        out = []
        for s, h in held.items():
            if h > 0:
                end = part >= 1.0 or h * (1.0 - part) < SMALL
                out.append(CoreOrder(s, "EXIT" if end else "TRIM", h if end else h * part, "Core makes room for trades", True))
        return out
    usable = {s: float(v) for s, v in vols.items() if v and v > 0}
    if full <= 0 or not usable:
        return []
    total = min(full, max(0.0, top - trades - wanted))
    unit = total / sum(1.0 / v for v in usable.values())
    out = []
    for s, v in usable.items():
        if reviewed.get(s) == month:
            continue
        reviewed[s] = month
        target, h = unit / v, held.get(s, 0.0)
        if h < target * (1.0 - BAND) and target - h >= SMALL:
            out.append(CoreOrder(s, "BUY", target - h, "Core: money that stays invested"))
        elif h > target * (1.0 + BAND) and h - target >= SMALL:
            out.append(CoreOrder(s, "TRIM", h - target, "Core: back to its target size"))
    return out
