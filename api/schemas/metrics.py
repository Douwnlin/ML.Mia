from pydantic import BaseModel


class MetricsResponse(BaseModel):
    total_pnl: float = 0.0
    win_rate: float = 0.0
    sharpe: float = 0.0
    max_drawdown: float = 0.0
    trades: int = 0
