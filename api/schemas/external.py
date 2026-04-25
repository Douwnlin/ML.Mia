"""
HTTP contract for POST /api/external/decision.

Keep in sync with:
- `shared/config.schema.json` + `shared/decision.schema.json` (JSON Schema)
- `shared/src/schemas.ts` (Zod) and OpenAPI export (`shared/openapi.json`)
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class BrainDecisionMetadata(BaseModel):
    """Learning/UI sync: P(win) used or supplied, regime label, effective config snapshot."""

    pwin: float = Field(ge=0.0, le=1.0, default=0.5)
    regime: str = Field(default="", description="Agent/inferred regime; UNKNOWN when missing.")
    config_used: dict[str, Any] = Field(default_factory=dict)
    strategy_agent: str = Field(
        default="",
        description="Selected strategy agent when multi-agent stack ran (e.g. trend_agent).",
    )


class ExternalDecisionResponse(BaseModel):
    """Stable agent contract: WAIT = no trade / hold flat (never null fields)."""

    signal: Literal["BUY", "SELL", "WAIT"]
    confidence: float = Field(ge=0.0, le=1.0)
    pwin: float = Field(ge=0.0, le=1.0, default=0.5, description="Model / fused P(win) used for sizing and gates.")
    regime: str = Field(default="", description="MIA regime label (aligned with metadata.regime).")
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
    metadata: BrainDecisionMetadata
    version: str = Field(min_length=1, description="API contract version for agent compatibility checks")


class BrainFeedbackResponse(BaseModel):
    """POST /api/brain/feedback — always returns 200 with explicit ok flag."""

    ok: bool
    ingested_pwin: bool = False
    ingested_rl: bool = False
    feature_dim: int = 0
    message: str = ""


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
