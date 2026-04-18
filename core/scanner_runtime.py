"""
Market scanner used by API + sim loop (single @traced("scan_markets") source of truth).
"""

from __future__ import annotations

from core.runtime_health import traced
from data.coinbase_markets import scan_top_liquid_pairs


@traced("scan_markets")
def run_scan_markets(*, limit: int = 5) -> dict[str, object]:
    ranked = scan_top_liquid_pairs(limit=limit)
    assets = [str(r["symbol"]) for r in ranked]
    return {"assets": assets, "ranked": ranked}
