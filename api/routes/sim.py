from datetime import datetime, timezone

from fastapi import APIRouter, Query

from api.schemas.sim import (
    ActionResult,
    RuntimeConfigUpdate,
    SimConfigUpdate,
    SimResetRequest,
    SimStateResponse,
    SimTradeResponse,
)
from core.config_runtime import clamp_runtime_config
from core.persistence import (
    load_sim_audit_trades,
    load_sim_state,
    load_sim_trades,
    reset_sim,
    save_sim_state,
)
from core.pipeline_tick import warmup_after_sim_start


router = APIRouter()


def _state_payload() -> SimStateResponse:
    return SimStateResponse(**load_sim_state())


@router.get("/state", response_model=SimStateResponse)
def get_state() -> SimStateResponse:
    return _state_payload()


@router.put("/config", response_model=ActionResult)
def put_config(payload: SimConfigUpdate) -> ActionResult:
    s = load_sim_state()
    kwargs: dict = {
        "running": False,
        "symbols": payload.symbols,
        "timeframe": payload.timeframe,
        "starting_capital": payload.starting_capital,
        "max_pos_pct": payload.max_pos_pct,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if payload.runtime_config is not None and len(payload.runtime_config) > 0:
        rc = dict(s.get("runtime_config") or {})
        for k, v in payload.runtime_config.items():
            rc[str(k)] = v
        kwargs["runtime_config"] = clamp_runtime_config(rc)
    save_sim_state(**kwargs)
    return ActionResult(state=_state_payload())


@router.put("/runtime-config", response_model=ActionResult)
def put_runtime_config(payload: RuntimeConfigUpdate) -> ActionResult:
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    rc.update(payload.patch)
    save_sim_state(
        runtime_config=clamp_runtime_config(rc),
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    return ActionResult(state=_state_payload())


@router.post("/start", response_model=ActionResult)
def post_start() -> ActionResult:
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    rc["user_stop_requested"] = False
    save_sim_state(
        running=True,
        system_status="RUNNING",
        shutdown_reason="",
        runtime_config=rc,
        failsafe_snapshot={"errors": 0, "status": "RUNNING", "reason": ""},
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    warmup_after_sim_start()
    return ActionResult(state=_state_payload())


@router.post("/stop", response_model=ActionResult)
def post_stop() -> ActionResult:
    s = load_sim_state()
    rc = dict(s.get("runtime_config") or {})
    rc["user_stop_requested"] = True
    save_sim_state(
        running=False,
        runtime_config=rc,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    return ActionResult(state=_state_payload())


@router.post("/reset", response_model=ActionResult)
def post_reset(payload: SimResetRequest) -> ActionResult:
    reset_sim(
        starting_capital=payload.starting_capital,
        symbol=payload.symbols[0],
        symbols=payload.symbols,
        max_pos_pct=payload.max_pos_pct,
        timeframe=payload.timeframe,
    )
    save_sim_state(updated_at=datetime.now(timezone.utc).isoformat())
    return ActionResult(state=_state_payload())


@router.get("/trades", response_model=list[SimTradeResponse])
def get_sim_trades(limit: int = Query(default=200, ge=1, le=5000)) -> list[SimTradeResponse]:
    return [SimTradeResponse(**trade) for trade in load_sim_trades(limit=limit)]


@router.get("/audit-trades")
def get_sim_audit_trades(limit: int = Query(default=500, ge=1, le=5000)) -> dict:
    """Terminal-style legs (BUY/SELL) — latest first."""
    return {"trades": load_sim_audit_trades(limit=limit)}
