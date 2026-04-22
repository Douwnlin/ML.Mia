"""
Market scanner used by API + sim loop (single @traced("scan_markets") source of truth).
"""

from __future__ import annotations

from core.runtime_health import traced
from data.coinbase_markets import scan_top_liquid_pairs


@traced("scan_markets")
def run_scan_markets(*, limit: int = 5, include_rotation: bool = False) -> dict[str, object]:
    ranked = scan_top_liquid_pairs(limit=limit)
    assets = [str(r["symbol"]) for r in ranked]
    out: dict[str, object] = {"assets": assets, "ranked": ranked}
    if include_rotation:
        try:
            from core.persistence import load_sim_state

            st = load_sim_state()
            rc = st.get("runtime_config") or {}
            out["asset_rotation"] = rc.get("asset_rotation")
            out["asset_rotation_config_enabled"] = bool(rc.get("asset_rotation_enabled"))
            out["bot_symbols"] = st.get("symbols") or []
        except Exception:
            out["asset_rotation"] = None
            out["asset_rotation_config_enabled"] = False
            out["bot_symbols"] = []
    return out
