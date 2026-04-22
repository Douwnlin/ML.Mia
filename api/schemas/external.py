"""HTTP contract for POST /api/external/decision — keep in sync with @mia/shared (Zod + OpenAPI)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ExternalDecisionResponse(BaseModel):
    """Stable agent contract: WAIT = no trade / hold flat (never null fields)."""

    signal: Literal["BUY", "SELL", "WAIT"]
    confidence: float = Field(ge=0.0, le=1.0)
    entryQuality: float = Field(ge=0.0, le=1.0)
    tradeGrade: Literal["A+", "A", "B", "C"]
    positionSize: float = Field(ge=0.0, le=1.0)
    tp: float = Field(
        ge=0.0,
        le=0.5,
        description="Take-profit fraction of price (0.02 = 2%). Use 0 when brain defers TP to the agent.",
    )
    sl: float = Field(ge=0.001, le=0.35, description="Stop-loss size as fraction of price")
    reasoning: list[str]
    version: str = Field(min_length=1, description="API contract version for agent compatibility checks")


class ExternalDecisionRequest(BaseModel):
    """POST /api/external/decision JSON body. Unknown fields ignored by this model; server accepts extra keys."""

    model_config = ConfigDict(extra="allow")

    symbol: str | None = None
    price: float | None = None
    indicators: dict[str, Any] | None = None
    config: dict[str, Any] | None = Field(
        default=None,
        description="Soft constraints: sizing, TP/SL overlays, thresholds, blockBuys/blockSells (clamped in brain).",
    )
    closes: list[Any] | None = None
    history: list[Any] | None = None
