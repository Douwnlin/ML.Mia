"""
Public, stateless decision API for external agents (e.g. Replit).

POST /api/external/decision — always returns 200 + JSON body (never 500).
"""

from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from core.decision_api_fields import default_api_quality_fields
from core.external_decision import safe_external_decision

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/external", tags=["external"])


@router.post("/decision")
async def post_external_decision(request: Request) -> JSONResponse:
    """Accept external market snapshot; return BUY | SELL | HOLD + confidence + reasoning."""
    raw: dict = {}
    try:
        body = await request.json()
        if isinstance(body, dict):
            raw = body
    except Exception as exc:
        logger.info("external_decision non-json body: %s", exc)

    tok = (os.getenv("MIA_EXTERNAL_DECISION_TOKEN") or os.getenv("EXTERNAL_DECISION_TOKEN") or "").strip()
    if tok:
        if request.headers.get("X-Mia-Token") != tok:
            return JSONResponse(
                status_code=200,
                content={
                    "signal": "HOLD",
                    "confidence": 0.0,
                    **default_api_quality_fields(),
                    "reasoning": ["Unauthorized: set header X-Mia-Token to match MIA_EXTERNAL_DECISION_TOKEN."],
                },
            )

    try:
        logger.debug("external_decision incoming keys=%s", list(raw.keys()))
        out = safe_external_decision(raw)
        logger.info(
            "external_decision symbol=%s signal=%s conf=%s",
            raw.get("symbol"),
            out.get("signal"),
            out.get("confidence"),
        )
        return JSONResponse(status_code=200, content=out)
    except Exception as exc:
        logger.exception("external_decision route: %s", exc)
        return JSONResponse(
            status_code=200,
            content={
                "signal": "HOLD",
                "confidence": 0.0,
                **default_api_quality_fields(),
                "reasoning": ["Fallback: error in decision engine"],
            },
        )


@router.get("/health")
def external_api_health() -> dict[str, str]:
    """Lightweight ping for external integrations."""
    return {"status": "ok", "surface": "external-decision"}
