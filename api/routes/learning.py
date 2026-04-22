"""Agent-runtime learning summaries + cockpit actions (P(win), regime, memory)."""

from __future__ import annotations

from fastapi import APIRouter, Query

from core.agent_learning import (
    force_retrain_pwin_model,
    get_memory_by_mode,
    get_memory_detail,
    get_pwin_model_summary,
    get_rotation_snapshot,
    get_threshold_optimizer_status,
)
from core.cockpit_regime import get_regime_prediction_public, rebuild_regime_prediction_snapshot
from core.learning_visibility import get_learning_status
from core.persistence import load_sim_state

router = APIRouter(prefix="/api/learning", tags=["learning"])


@router.get("/pwin-summary")
def pwin_summary(mode: str | None = Query(default="SIM")) -> dict:
    return get_pwin_model_summary(mode)


@router.get("/pwin-model")
def pwin_model(mode: str | None = Query(default="SIM")) -> dict:
    """Full P(win) head metrics for UI (accuracy, brier, sampleCount, lastTrainedAt)."""
    s = get_pwin_model_summary(mode)
    return {
        "accuracy": s.get("accuracy", 0.0),
        "brier": s.get("brier", 0.0),
        "sampleCount": s.get("sampleCount", 0),
        "lastTrainedAt": s.get("lastTrainedAt"),
        "status": s.get("status", "degraded"),
    }


@router.post("/pwin-model/retrain")
def pwin_model_retrain(mode: str | None = Query(default="SIM")) -> dict:
    out = force_retrain_pwin_model(mode)
    return {"ok": True, "model": out}


@router.get("/memory-summary")
def memory_summary(mode: str | None = Query(default="SIM")) -> dict:
    return get_memory_by_mode(mode)


@router.get("/memory")
def memory(mode: str | None = Query(default="SIM")) -> dict:
    return get_memory_detail(mode)


@router.get("/rotation-snapshot")
def rotation_snapshot(mode: str | None = Query(default="SIM")) -> dict:
    return get_rotation_snapshot(mode)


@router.get("/threshold-optimizer")
def threshold_optimizer() -> dict:
    st = load_sim_state() or {}
    rc = st.get("runtime_config") if isinstance(st.get("runtime_config"), dict) else {}
    return get_threshold_optimizer_status(rc)


@router.get("/regime-prediction")
def regime_prediction() -> dict:
    return get_regime_prediction_public()


@router.post("/regime-predict/rebuild")
def regime_predict_rebuild(symbol: str | None = Query(default=None)) -> dict:
    return rebuild_regime_prediction_snapshot(symbol)


@router.get("/status")
def learning_status() -> dict:
    st = get_learning_status()
    return {
        "lastTradeProcessed": st.get("lastTradeProcessed"),
        "lastLearningUpdate": st.get("lastLearningUpdate"),
        "lastPwinTrained": st.get("lastPwinTrained"),
        "lastAutoConfig": st.get("lastAutoConfig"),
        "pwinUpdated": bool(st.get("pwinUpdated")),
        "autoConfigTriggered": bool(st.get("autoConfigTriggered")),
        "updatedAt": st.get("updatedAt"),
    }
