"""
Brain ↔ UI sync: closed-trade feedback for continuous learning.
"""

from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Request

from api.schemas.external import BrainFeedbackResponse
from core.brain_feedback import safe_brain_feedback
from core.learning_features import MIA_LEARNING_FEATURE_DIM

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/brain", tags=["brain"])


@router.post("/feedback", response_model=BrainFeedbackResponse)
async def post_brain_feedback(request: Request) -> BrainFeedbackResponse:
    """
    Accept closed trade data → extract entry-causal features → P(win) + RL datasets.
    Same auth token as external decision when MIA_EXTERNAL_DECISION_TOKEN is set.
    """
    raw: dict = {}
    try:
        body = await request.json()
        if isinstance(body, dict):
            raw = body
    except Exception as exc:
        logger.info("brain_feedback non-json: %s", exc)

    tok = (os.getenv("MIA_EXTERNAL_DECISION_TOKEN") or os.getenv("EXTERNAL_DECISION_TOKEN") or "").strip()
    if tok and request.headers.get("X-Mia-Token") != tok:
        return BrainFeedbackResponse(
            ok=False,
            feature_dim=MIA_LEARNING_FEATURE_DIM,
            message="unauthorized — set header X-Mia-Token to match MIA_EXTERNAL_DECISION_TOKEN",
        )

    out = safe_brain_feedback(raw)
    return BrainFeedbackResponse.model_validate(out)


@router.get("/health")
def brain_health() -> dict[str, str]:
    return {"status": "ok", "surface": "brain-feedback"}
