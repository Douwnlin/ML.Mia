from pydantic import BaseModel, Field


class SimStateResponse(BaseModel):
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
    updated_at: str | None = None


class SimConfigUpdate(BaseModel):
    symbols: list[str] = Field(default_factory=list, min_length=1, max_length=5)
    timeframe: str
    starting_capital: float = Field(gt=0)
    max_pos_pct: float = Field(gt=0, le=1)


class SimResetRequest(BaseModel):
    symbols: list[str] = Field(default_factory=lambda: ["BTC-USD"], min_length=1, max_length=5)
    timeframe: str = "15m"
    starting_capital: float = Field(default=10000, gt=0)
    max_pos_pct: float = Field(default=0.02, gt=0, le=1)


class ActionResult(BaseModel):
    ok: bool = True
    state: SimStateResponse


class SimTradeResponse(BaseModel):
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
