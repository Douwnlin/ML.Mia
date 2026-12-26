from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from core.markets import MAX_SYMBOLS


class SimStateResponse(BaseModel):
    """Sim snapshot for UI — includes `runtime_config` (brain / risk / TP-SL / RL knobs)."""

    running: bool
    symbol: str
    symbols: list[str]
    timeframe: str
    starting_capital: float
    equity: float
    peak_equity: float
    drawdown: float
    drawdown_mode: str
    max_pos_pct: float
    current_exposure: float
    brain_score: float
    brain_mode: str
    brain_max_exposure: float
    brain_max_positions: int
    market_sentiment: str
    news_risk_score: float
    news_positive_score: float
    execution_mode: str = Field(default="SIM", description="SIM / LIVE execution context")
    runtime_config: dict[str, Any] = Field(
        default_factory=dict,
        description="Clamped runtime brain config (merged with defaults server-side).",
    )
    updated_at: str | None = None


class SimConfigUpdate(BaseModel):
    symbols: list[str] = Field(default_factory=list, min_length=1, max_length=MAX_SYMBOLS)
    timeframe: str
    starting_capital: float = Field(gt=0)
    max_pos_pct: float = Field(gt=0, le=1)
    runtime_config: dict[str, Any] | None = Field(
        default=None,
        description="Optional shallow merge into persisted runtime_config (then clamped). Omit to leave unchanged.",
    )


class RuntimeConfigUpdate(BaseModel):
    """PATCH-style body: shallow-merge `patch` into sim `runtime_config`, then clamp."""

    patch: dict[str, Any] = Field(
        default_factory=dict,
        description="Key/value overrides for runtime_config (snake_case keys as in core/config_runtime.py).",
    )


class SimResetRequest(BaseModel):
    symbols: list[str] = Field(default_factory=lambda: ["BTC-USD"], min_length=1, max_length=MAX_SYMBOLS)
    timeframe: str = "15m"
    starting_capital: float = Field(default=10000, gt=0)
    max_pos_pct: float = Field(default=0.02, gt=0, le=1)


class ActionResult(BaseModel):
    ok: bool = True
    state: SimStateResponse


class SimTradeResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    timestamp: str
    symbol: str
    scenario: str | None = None
    strategy: str | None = None
    side: str
    entry: float
    exit: float
    gross_pnl: float
    fees: float
    pnl: float
    max_price_after_entry: float | None = None
    min_price_after_entry: float | None = None
    mfe_pct: float | None = None
    mae_pct: float | None = None
    duration_sec: float | None = None
    trade_grade: str | None = None
    market_regime: str | None = None
    execution_mode: str | None = None
