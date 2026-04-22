"""Cockpit: trigger a single-symbol decision using live or supplied price."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from core.external_decision import safe_external_decision

router = APIRouter(prefix="/api/trading", tags=["trading"])


class RunSymbolBody(BaseModel):
    symbol: str = Field(default="BTC-USD", min_length=3)
    price: float | None = Field(default=None, gt=0, description="Optional; fetches Coinbase last if omitted")
    config: dict[str, Any] | None = None
    executionMode: str | None = None


@router.post("/run-symbol")
def post_run_symbol(body: RunSymbolBody) -> dict[str, Any]:
    sym = body.symbol.strip()
    price = body.price
    if price is None:
        from data.coinbase_price import get_last_price

        price = get_last_price(sym)
    payload: dict[str, Any] = {
        "symbol": sym,
        "price": float(price),
        "indicators": {"rsi": 50.0, "macd": 0.0, "macdSignal": 0.0},
    }
    if body.config:
        payload["config"] = body.config
    if body.executionMode:
        payload["executionMode"] = body.executionMode
    decision = safe_external_decision(payload)
    return {"ok": True, "symbol": sym, "price": float(price), "decision": decision}
