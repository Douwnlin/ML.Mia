from pydantic import BaseModel


class OrderResponse(BaseModel):
    id: str | None = None
    symbol: str | None = None
    side: str | None = None
    status: str | None = None
    retries: int = 0
    filled_price: float | None = None
    timestamp: str | None = None
