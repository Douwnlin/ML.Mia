import os
from datetime import datetime, timezone

from core.runtime_health import traced_method
from core.utils.rounding import round2
from core.system_control import is_capital_safe_mode, is_safe_mode
from core.system_stability import get_weighted_stability_pct
from core.capital_guard import buy_cost_usd, can_execute_buy, can_execute_sell_leg
from core.precision import (
    floor_quantity,
    normalize_order_quantity,
    rescale_fee_proportional,
    round_price,
)


_HALT_BELOW = 40
_QTY_EPS = 1e-18


def _fmt_qty(symbol: str, q: float) -> float:
    """Never round up vs the capital-checked quantity — stay at or below normalized size."""
    return floor_quantity(symbol, float(q))


class ExecutionRouter:
    def __init__(self, mode: str = "SIM", exchange=None, oms=None):
        self.mode = str(mode or "SIM").upper()
        self.exchange = exchange
        self.oms = oms

    def set_mode(self, mode: str) -> None:
        self.mode = str(mode or "SIM").upper()

    @traced_method("ExecutionRouter.execute")
    def execute(
        self,
        symbol: str,
        side: str,
        size: float,
        price: float,
        *,
        capital_context: dict | None = None,
    ) -> dict:
        side_l = str(side or "").lower()
        ctx = capital_context if isinstance(capital_context, dict) else None
        price_f = float(price)

        max_pos = None
        if ctx is not None and ctx.get("max_sell_quantity") is not None:
            max_pos = float(ctx["max_sell_quantity"])

        raw_qty = float(size)
        qty_norm = normalize_order_quantity(
            symbol,
            raw_qty,
            side=side_l,
            max_position_quantity=max_pos if side_l == "sell" else None,
        )
        if raw_qty > _QTY_EPS and qty_norm <= 0.0:
            return {
                "status": "skipped",
                "skipped": True,
                "reason": "QUANTITY_TOO_SMALL",
                "mode": self.mode,
                "symbol": symbol,
            }

        min_q = float(ctx.get("min_trade_quantity") or 0.0) if ctx is not None else 0.0
        if min_q > 0.0 and qty_norm > _QTY_EPS:
            full_liquidation = (
                side_l == "sell"
                and max_pos is not None
                and qty_norm >= float(max_pos) - 1e-12
            )
            if not full_liquidation and qty_norm + 1e-15 < min_q:
                return {
                    "status": "skipped",
                    "skipped": True,
                    "reason": "MIN_TRADE_SIZE",
                    "mode": self.mode,
                    "symbol": symbol,
                    "quantity": qty_norm,
                    "min_trade_quantity": min_q,
                }

        raw_notional = raw_qty * price_f
        eff_notional = qty_norm * price_f

        if side_l == "buy":
            if ctx is None:
                return {
                    "status": "skipped",
                    "skipped": True,
                    "reason": "MISSING_CAPITAL_CONTEXT",
                    "mode": self.mode,
                    "symbol": symbol,
                }
            fee_u = float(ctx.get("fee_usd") or 0.0)
            fee_adj = rescale_fee_proportional(fee_u, raw_notional, eff_notional)
            cost = buy_cost_usd(qty_norm, price_f, fee_adj)
            cap_depleted = bool(ctx.get("capital_safe_mode")) or is_capital_safe_mode()
            ok, reason = can_execute_buy(
                cost,
                float(ctx.get("available_balance", 0.0)),
                min_buffer=float(ctx.get("min_buffer") or 0.0),
                capital_safe_mode=cap_depleted,
            )
            if not ok:
                return {
                    "status": "skipped",
                    "skipped": True,
                    "reason": reason,
                    "mode": self.mode,
                    "symbol": symbol,
                    "cost": round2(cost) if reason != "INVALID_INPUT" else cost,
                }
        elif side_l == "sell":
            if ctx is None:
                return {
                    "status": "skipped",
                    "skipped": True,
                    "reason": "MISSING_CAPITAL_CONTEXT",
                    "mode": self.mode,
                    "symbol": symbol,
                }
            ok_s, reason_s = can_execute_sell_leg(has_open_position=bool(ctx.get("has_open_position")))
            if not ok_s:
                return {
                    "status": "skipped",
                    "skipped": True,
                    "reason": reason_s,
                    "mode": self.mode,
                    "symbol": symbol,
                }
            if max_pos is not None and qty_norm > float(max_pos) + 1e-12:
                return {
                    "status": "skipped",
                    "skipped": True,
                    "reason": "EXCEEDS_POSITION",
                    "mode": self.mode,
                    "symbol": symbol,
                }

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
            return self.simulate(symbol, side, qty_norm, price_f)
        if self.mode == "SANDBOX":
            return self.sandbox(symbol, side, qty_norm, price_f)
        if self.mode == "LIVE":
            return self.live(symbol, side, qty_norm)
        return {"status": "rejected", "reason": f"Unknown mode {self.mode}"}

    def simulate(self, symbol: str, side: str, size: float, price: float) -> dict:
        sz = _fmt_qty(symbol, float(size))
        px = round_price(symbol, float(price))
        if self.oms is not None:
            try:
                oid = self.oms.create_order(symbol, side, float(sz))
                ord_result = self.oms.submit_order(oid)
                fp = round_price(symbol, float((ord_result or {}).get("filled_price") or px))
                return {
                    "status": "filled",
                    "mode": "SIM",
                    "symbol": symbol,
                    "side": side,
                    "size": sz,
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
            "size": sz,
            "price": px,
        }

    def sandbox(self, symbol: str, side: str, size: float, price: float) -> dict:
        sz = _fmt_qty(symbol, float(size))
        px = round_price(symbol, float(price))
        if self.oms is not None:
            try:
                oid = self.oms.create_order(symbol, side, float(sz))
                ord_result = self.oms.submit_order(oid)
                fp = round_price(symbol, float((ord_result or {}).get("filled_price") or px))
                return {
                    "status": "paper_trade",
                    "mode": "SANDBOX",
                    "symbol": symbol,
                    "side": side,
                    "size": sz,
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
            "size": sz,
            "price": px,
        }

    def live(self, symbol: str, side: str, size: float) -> dict:
        sz = float(size)
        key = os.getenv("COINBASE_API_KEY") or os.getenv("API_KEY")
        secret = os.getenv("COINBASE_SECRET") or os.getenv("API_SECRET")
        if not key or not secret:
            return {"status": "rejected", "mode": "LIVE", "reason": "Missing Coinbase API credentials"}
        if self.oms is not None:
            order = self.oms.execute(symbol, side, sz)
            return {
                "status": str(order.get("status", "")).lower(),
                "mode": "LIVE",
                "order": order,
                "size": sz,
            }
        if self.exchange is None:
            return {"status": "rejected", "mode": "LIVE", "reason": "Exchange client unavailable"}
        try:
            order = self.exchange.create_market_order(symbol, side, sz)
            return {"status": "filled", "mode": "LIVE", "order": order, "size": sz}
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
