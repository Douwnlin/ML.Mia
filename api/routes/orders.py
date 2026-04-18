from fastapi import APIRouter, Query

from api.schemas.orders import OrderResponse
from core.persistence import load_orders


router = APIRouter()


@router.get("/orders", response_model=list[OrderResponse])
def get_orders(limit: int = Query(default=50, ge=1, le=1000)) -> list[OrderResponse]:
    return [OrderResponse(**order) for order in load_orders(limit=limit)]
