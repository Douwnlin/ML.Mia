import os
from datetime import datetime, timezone

from core.runtime_health import traced_method
from core.utils.rounding import round2, round6
from core.system_control import is_safe_mode
from core.system_stability import get_weighted_stability_pct


_HALT_BELOW = 40


class ExecutionRouter:
    def __init__(self, mode: str = "SIM", exchange=None, oms=None):
        self.mode = str(mode or "SIM").upper()
        self.exchange = exchange
        self.oms = oms

    def set_mode(self, mode: str) -> None:
        self.mode = str(mode or "SIM").upper()

    @traced_method("ExecutionRouter.execute")
    def execute(self, symbol: str, side: str, size: float, price: float) -> dict:
        # Safe mode blocks real / irreversible execution; SIM/SANDBOX paper fills still run for learning.
        if is_safe_mode() and self.mode == "LIVE":
            return {"status": "skipped", "reason": "safe_mode", "mode": self.mode}
        # Paper modes must not halt when stability dips — LIVE only uses the stability gate.
        if self.mode not in ("SIM", "SANDBOX"):
            stab = get_weighted_stability_pct()
            if stab < _HALT_BELOW:
                return {
                    "status": "skipped",
                    "reason": "system_unstable",
                    "mode": self.mode,
                    "stability_score": stab,
                }
        if self.mode == "SIM":
            return self.simulate(symbol, side, size, price)
        if self.mode == "SANDBOX":
            return self.sandbox(symbol, side, size, price)
        if self.mode == "LIVE":
            return self.live(symbol, side, size)
        return {"status": "rejected", "reason": f"Unknown mode {self.mode}"}

    def simulate(self, symbol: str, side: str, size: float, price: float) -> dict:
        if self.oms is not None:
            try:
                oid = self.oms.create_order(symbol, side, float(size))
                ord_result = self.oms.submit_order(oid)
                fp = round2(float((ord_result or {}).get("filled_price") or price))
                return {
                    "status": "filled",
                    "mode": "SIM",
                    "symbol": symbol,
                    "side": side,
                    "size": round6(size),
                    "price": fp,
                    "order": ord_result,
                }
            except Exception as exc:
                return {"status": "rejected", "mode": "SIM", "reason": str(exc)}
        return {
            "status": "filled",
            "mode": "SIM",
            "symbol": symbol,
            "side": side,
            "size": round6(size),
            "price": round2(float(price)),
        }

    def sandbox(self, symbol: str, side: str, size: float, price: float) -> dict:
        if self.oms is not None:
            try:
                oid = self.oms.create_order(symbol, side, float(size))
                ord_result = self.oms.submit_order(oid)
                fp = round2(float((ord_result or {}).get("filled_price") or price))
                return {
                    "status": "paper_trade",
                    "mode": "SANDBOX",
                    "symbol": symbol,
                    "side": side,
                    "size": round6(size),
                    "price": fp,
                    "order": ord_result,
                }
            except Exception as exc:
                return {"status": "rejected", "mode": "SANDBOX", "reason": str(exc)}
        return {
            "status": "paper_trade",
            "mode": "SANDBOX",
            "symbol": symbol,
            "side": side,
            "size": round6(size),
            "price": round2(float(price)),
        }

    def live(self, symbol: str, side: str, size: float) -> dict:
        key = os.getenv("COINBASE_API_KEY") or os.getenv("API_KEY")
        secret = os.getenv("COINBASE_SECRET") or os.getenv("API_SECRET")
        if not key or not secret:
            return {"status": "rejected", "mode": "LIVE", "reason": "Missing Coinbase API credentials"}
        if self.oms is not None:
            order = self.oms.execute(symbol, side, float(size))
            return {"status": str(order.get("status", "")).lower(), "mode": "LIVE", "order": order}
        if self.exchange is None:
            return {"status": "rejected", "mode": "LIVE", "reason": "Exchange client unavailable"}
        try:
            order = self.exchange.create_market_order(symbol, side, float(size))
            return {"status": "filled", "mode": "LIVE", "order": order}
        except Exception as exc:
            return {"status": "rejected", "mode": "LIVE", "reason": str(exc)}

    def sync(self) -> dict:
        if self.exchange is None:
            return {"ok": False, "reason": "Exchange unavailable"}
        try:
            positions = self.exchange.fetch_positions()
        except Exception:
            positions = []
        try:
            balance = self.exchange.fetch_balance()
        except Exception:
            balance = {}
        return {
            "ok": True,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "positions_count": len(positions) if isinstance(positions, list) else 0,
            "balance_keys": list(balance.keys())[:10] if isinstance(balance, dict) else [],
        }
