"""Agent-runtime learning summaries for health / Replit integrations."""

from __future__ import annotations

from fastapi import APIRouter, Query

from core.agent_learning import (
    get_memory_by_mode,
    get_pwin_model_summary,
    get_rotation_snapshot,
    get_threshold_optimizer_status,
)
from core.persistence import load_sim_state

router = APIRouter(prefix="/api/learning", tags=["learning"])


@router.get("/pwin-summary")
def pwin_summary(mode: str | None = Query(default="SIM")) -> dict:
    return get_pwin_model_summary(mode)


@router.get("/memory-summary")
def memory_summary(mode: str | None = Query(default="SIM")) -> dict:
    return get_memory_by_mode(mode)


@router.get("/rotation-snapshot")
def rotation_snapshot(mode: str | None = Query(default="SIM")) -> dict:
    return get_rotation_snapshot(mode)


@router.get("/threshold-optimizer")
def threshold_optimizer() -> dict:
    st = load_sim_state() or {}
    rc = st.get("runtime_config") if isinstance(st.get("runtime_config"), dict) else {}
    return get_threshold_optimizer_status(rc)
