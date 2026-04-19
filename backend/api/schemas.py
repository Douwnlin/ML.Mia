from typing import Optional

from pydantic import BaseModel, Field


class BotStatus(BaseModel):
    running: bool
    live_running: bool = False
    simulation_running: bool = False
    mode: str
    execution_mode: str = "SIM"
    system_status: str = "RUNNING"
    shutdown_reason: str = ""
    user_stop_requested: bool = False
    symbols: list[str]
    timeframe: str
    effective_timeframe: str = "1m"
    equity: float
    equity_book_usd: Optional[float] = None
    recovery_mode: str = "NORMAL"
    recovery_drawdown: float = 0.0
    capital_safe_mode: bool = False
    capital_snapshot: dict = Field(default_factory=dict)
    display_currency: str = "GBP"
    display_currency_symbol: str = "£"
    display_fx_per_usd: float = 0.79
    book_currency: str = "USD"


class PortfolioResponse(BaseModel):
    equity: list[float]
    trades: list[dict]
    pnl: float
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    open_positions: list[dict] = Field(default_factory=list)
    closed_trade_count: int = 0
    open_position_count: int = 0
    # Simulation ledger breakdown (cash ≈ equity − open exposure; gain_pot from profit-lock state).
    cash: float = 0.0
    invested: float = 0.0
    gain_pot: float = 0.0
    # Terminal-style legs (BUY/SELL) for paper sim — latest first.
    audit_trades: list[dict] = Field(default_factory=list)
    display_currency: str = "GBP"
    display_currency_symbol: str = "£"
    display_fx_per_usd: float = 0.79
    book_currency: str = "USD"


class ActionResponse(BaseModel):
    message: str
