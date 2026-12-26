"""
Real orders on Coinbase Advanced for the LIVE account. Spot only, no borrowing, no transfers.

Every order carries an ID that MIA stores before sending. Coinbase returns the existing order when an ID
is reused, so sending again after a crash or timeout cannot buy or sell twice.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal
from typing import Any

import ccxt

from core.markets import CRYPTO_MIX

QUOTES = ("EUR", "USDC", "USD", "GBP")
DONE = {"FILLED", "CANCELLED", "EXPIRED", "FAILED"}


class Rejected(RuntimeError):
    """Coinbase refused: the order does not exist."""


class Unclear(RuntimeError):
    """No clear answer (timeout, outage): the order may exist, so ask again with the same ID."""


def product_id(symbol: str, quote: str) -> str:
    return f"{symbol.split('-')[0]}-{quote}"


def clean_secret(secret: str) -> str:
    """Accepts the key as shown in Coinbase's file, where line breaks are written as \\n."""
    s = secret.strip().strip('"').replace("\\n", "\n").strip()
    return s + "\n" if s.startswith("-----BEGIN") else s


def floor_to(value: float, step: str) -> str:
    q = Decimal(step)
    return format((Decimal(repr(float(value))) / q).to_integral_value(rounding=ROUND_DOWN) * q, "f")


class CoinbaseLive:
    def __init__(self, key: str, secret: str, quote: str = "EUR", client: Any = None):
        if quote not in QUOTES:
            raise ValueError("Unknown currency")
        self.quote = quote
        self.api = client or ccxt.coinbase(
            {"apiKey": key.strip(), "secret": clean_secret(secret), "enableRateLimit": True, "timeout": 15000}
        )
        self.products: dict[str, dict[str, str]] = {}

    def _call(self, name: str, params: dict | None = None) -> dict:
        try:
            return getattr(self.api, name)(params or {})
        except (ccxt.NetworkError, ccxt.ExchangeNotAvailable) as exc:
            raise Unclear(f"Coinbase did not answer: {str(exc)[:160]}") from exc
        except ccxt.BaseError as exc:
            raise Rejected(str(exc)[:200]) from exc

    # ---- account -----------------------------------------------------------

    def permissions(self) -> dict[str, bool]:
        r = self._call("v3PrivateGetBrokerageKeyPermissions")
        return {k: r.get(k) in (True, "true") for k in ("can_view", "can_trade", "can_transfer")}

    def balances(self) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        params: dict[str, Any] = {"limit": 250}
        for _ in range(20):
            r = self._call("v3PrivateGetBrokerageAccounts", params)
            for a in r.get("accounts") or []:
                b = out.setdefault(str(a.get("currency")), {"available": 0.0, "hold": 0.0})
                b["available"] += float((a.get("available_balance") or {}).get("value") or 0)
                b["hold"] += float((a.get("hold") or {}).get("value") or 0)
            if r.get("has_next") not in (True, "true") or not r.get("cursor"):
                break
            params["cursor"] = r["cursor"]
        return out

    def load_products(self) -> dict[str, dict[str, str]]:
        """Which of MIA's coins this account can trade in the chosen currency, with their step sizes."""
        found = {}
        for sym in CRYPTO_MIX:
            try:
                p = self._call("v3PrivateGetBrokerageProductsProductId", {"product_id": product_id(sym, self.quote)})
            except Rejected:
                continue
            blocked = [p.get(k) in (True, "true") for k in ("trading_disabled", "is_disabled", "cancel_only", "view_only")]
            if any(blocked) or not p.get("base_increment"):
                continue
            found[sym] = {
                "base_step": str(p["base_increment"]),
                "price_step": str(p.get("price_increment") or p["quote_increment"]),
                "base_min": str(p.get("base_min_size") or p["base_increment"]),
                "quote_min": str(p.get("quote_min_size") or "1"),
            }
        self.products = found
        return found

    # ---- orders ------------------------------------------------------------

    def size_problem(self, symbol: str, qty: float, price: float) -> str | None:
        p = self.products.get(symbol)
        if p is None:
            return f"{symbol.split('-')[0]} cannot be traded in {self.quote} on this account"
        if qty < float(p["base_min"]) or qty * price < float(p["quote_min"]):
            return "Below Coinbase's smallest order"
        return None

    def round_qty(self, symbol: str, qty: float) -> float:
        return float(floor_to(qty, self.products[symbol]["base_step"]))

    def is_dust(self, symbol: str, qty: float, price: float) -> bool:
        return qty <= 0 or self.size_problem(symbol, qty, price) is not None

    def _body(self, symbol: str, side: str, qty: float, price: float, until: float | None) -> dict:
        p = self.products[symbol]
        order = {"base_size": floor_to(qty, p["base_step"]), "limit_price": floor_to(price, p["price_step"])}
        if until is None:
            config = {"sor_limit_ioc": order}  # fill now at this price or better, drop the rest
        else:
            end = datetime.fromtimestamp(math.ceil(until), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            # Coinbase itself ends the order at this time, even if MIA is closed by then.
            config = {"limit_limit_gtd": {**order, "end_time": end, "post_only": False}}
        return {"product_id": product_id(symbol, self.quote), "side": side.upper(), "order_configuration": config}

    def preview(self, symbol: str, side: str, qty: float, price: float) -> None:
        """Ask Coinbase whether it would accept an order. Nothing is bought or sold."""
        r = self._call("v3PrivatePostBrokerageOrdersPreview", self._body(symbol, side, qty, price, None))
        errs = [str(e) for e in r.get("errs") or []]
        if errs:
            raise Rejected(", ".join(errs)[:200])

    def place(self, order_id: str, symbol: str, side: str, qty: float, price: float, until: float | None) -> str:
        r = self._call(
            "v3PrivatePostBrokerageOrders", {"client_order_id": order_id, **self._body(symbol, side, qty, price, until)}
        )
        if r.get("success") not in (True, "true"):
            e = r.get("error_response") or {}
            raise Rejected(str(e.get("message") or e.get("error") or r.get("failure_reason") or "Order refused")[:200])
        placed = (r.get("success_response") or {}).get("order_id") or r.get("order_id")
        if not placed:
            raise Unclear("Coinbase confirmed the order without a number")
        return str(placed)

    def order(self, exchange_id: str) -> dict[str, Any]:
        o = self._call("v3PrivateGetBrokerageOrdersHistoricalOrderId", {"order_id": exchange_id}).get("order") or {}
        if not o.get("status"):
            raise Unclear("Coinbase returned no order status")
        settled = o.get("settled")
        status = str(o["status"]).upper()
        return {
            "status": status,
            # A filled order can report its fees a moment later; wait for the settled figures.
            "done": status in DONE and not (status == "FILLED" and settled in (False, "false")),
            "qty": float(o.get("filled_size") or 0),
            "price": float(o.get("average_filled_price") or 0),
            "fee": float(o.get("total_fees") or 0),
        }

    def cancel(self, exchange_id: str) -> None:
        self._call("v3PrivatePostBrokerageOrdersBatchCancel", {"order_ids": [exchange_id]})
