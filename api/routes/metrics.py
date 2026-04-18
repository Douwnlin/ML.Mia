from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query

from analysis.metrics import compute_metrics
from api.schemas.metrics import MetricsResponse
from core.persistence import load_sim_state, load_sim_trades


router = APIRouter()


def _to_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@router.get("/metrics", response_model=MetricsResponse)
def get_metrics(days: int = Query(default=30, ge=1, le=3650)) -> MetricsResponse:
    all_trades = load_sim_trades(limit=5000)
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    filtered = [t for t in all_trades if (_to_dt(t.get("timestamp")) or cutoff) >= cutoff]

    state = load_sim_state()
    starting_capital = float(state.get("starting_capital", 0.0))
    running = starting_capital
    equity_curve = [running]
    for trade in filtered:
        running += float(trade.get("pnl", 0.0))
        equity_curve.append(running)

    raw = compute_metrics(filtered, equity_curve)
    return MetricsResponse(
        total_pnl=float(raw.get("total_pnl", 0.0)),
        win_rate=float(raw.get("win_rate", 0.0)),
        sharpe=float(raw.get("sharpe", 0.0)),
        max_drawdown=float(raw.get("max_drawdown", 0.0)),
        trades=len(filtered),
    )
