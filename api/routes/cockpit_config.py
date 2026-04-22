"""System cockpit: auto-config control (expectancy optimiser)."""

from __future__ import annotations

from fastapi import APIRouter

from core.auto_configuration import (
    clear_auto_config_overrides,
    force_run_auto_configuration_now,
    get_auto_config_snapshot,
)

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("/auto-config")
def get_auto_config() -> dict:
    return get_auto_config_snapshot()


@router.post("/auto-config/run")
def post_auto_config_run() -> dict:
    return force_run_auto_configuration_now()


@router.post("/auto-config/clear-overrides")
def post_auto_config_clear() -> dict:
    return clear_auto_config_overrides()
