"""
Public, stateless decision API for external agents (e.g. Replit).

POST /api/external/decision — always returns 200 + JSON body (never 500).
"""

from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Request

from api.schemas.external import ExternalDecisionResponse
from core.decision_api_fields import merge_api_quality_fields
from core.external_decision import safe_external_decision
from core.external_decision_config import (
    apply_external_config_overlay,
    apply_external_position_cap,
    clamp_external_request_config,
    config_used_for_api,
    prepare_external_request_payload,
)
from core.external_decision_contract import (
    MIA_EXTERNAL_DECISION_API_VERSION,
    default_decision_metadata,
    format_safe_fallback_reason,
    resolve_external_tp_sl_for_api,
    summarize_external_payload,
    validate_external_decision,
)
from core.persistence import load_sim_state

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/external", tags=["external"])


@router.post("/decision", response_model=ExternalDecisionResponse)
async def post_external_decision(request: Request) -> ExternalDecisionResponse:
    """Pure decision API for agents: structured decision only (no execution)."""
    raw: dict = {}
    try:
        body = await request.json()
        if isinstance(body, dict):
            raw = body
    except Exception as exc:
        logger.info("external_decision non-json body: %s", exc)

    logger.info("external_decision input=%s", summarize_external_payload(raw))

    tok = (os.getenv("MIA_EXTERNAL_DECISION_TOKEN") or os.getenv("EXTERNAL_DECISION_TOKEN") or "").strip()
    if tok:
        if request.headers.get("X-Mia-Token") != tok:
            if isinstance(raw.get("config"), dict):
                _, ext, _ = prepare_external_request_payload({"config": raw.get("config")})
            else:
                ext = clamp_external_request_config(None)
            st = load_sim_state()
            st_eff = apply_external_config_overlay(st, ext)
            iq = merge_api_quality_fields(
                str(raw.get("symbol") or "").strip() or None,
                st_eff,
            )
            iq = apply_external_position_cap(iq, ext)
            tp, sl, _ = resolve_external_tp_sl_for_api(
                str(raw.get("symbol") or "").strip() or None,
                st_eff,
                trade_grade=str(iq.get("tradeGrade") or "C"),
                signal="WAIT",
                confidence=0.0,
            )
            md = default_decision_metadata(config_used=config_used_for_api(ext))
            out = validate_external_decision(
                {
                    "signal": "WAIT",
                    "confidence": 0.0,
                    **iq,
                    "tp": tp,
                    "sl": sl,
                    "metadata": md,
                    "reasoning": [
                        format_safe_fallback_reason(
                            "unauthorized — set header X-Mia-Token to match MIA_EXTERNAL_DECISION_TOKEN"
                        )
                    ],
                    "version": MIA_EXTERNAL_DECISION_API_VERSION,
                }
            )
            logger.info("external_decision output=%s", out)
            return ExternalDecisionResponse.model_validate(out)

    try:
        out = safe_external_decision(raw)
        logger.info("external_decision output=%s", out)
        return ExternalDecisionResponse.model_validate(out)
    except Exception as exc:
        logger.exception("external_decision route: %s", exc)
        if isinstance(raw.get("config"), dict):
            _, ext, _ = prepare_external_request_payload({"config": raw.get("config")})
        else:
            ext = clamp_external_request_config(None)
        st = load_sim_state()
        st_eff = apply_external_config_overlay(st, ext)
        sym = str(raw.get("symbol") or "").strip() or None
        iq = merge_api_quality_fields(sym, st_eff)
        iq = apply_external_position_cap(iq, ext)
        tp, sl, _ = resolve_external_tp_sl_for_api(
            sym,
            st_eff,
            trade_grade=str(iq.get("tradeGrade") or "C"),
            signal="WAIT",
            confidence=0.0,
        )
        md = default_decision_metadata(config_used=config_used_for_api(ext))
        out = validate_external_decision(
            {
                "signal": "WAIT",
                "confidence": 0.0,
                **iq,
                "tp": tp,
                "sl": sl,
                "metadata": md,
                "reasoning": [format_safe_fallback_reason("error in decision engine")],
                "version": MIA_EXTERNAL_DECISION_API_VERSION,
            }
        )
        logger.info("external_decision output=%s", out)
        return ExternalDecisionResponse.model_validate(out)


@router.get("/health")
def external_api_health() -> dict[str, str]:
    """Lightweight ping for external integrations."""
    return {"status": "ok", "surface": "external-decision"}
