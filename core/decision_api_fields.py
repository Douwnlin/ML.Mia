"""
Shared extraction of entry quality / trade grade / position size for HTTP and WS consumers.
"""

from __future__ import annotations

import math
from typing import Any


def default_api_quality_fields() -> dict[str, Any]:
    return {
        "entryQuality": 0.0,
        "tradeGrade": "C",
        "positionSize": 0.0,
    }


def _norm_sym(s: str | None) -> str:
    return str(s or "").strip().replace("/", "-")


def _clamp01(x: float) -> float:
    if not math.isfinite(x):
        return 0.0
    return float(max(0.0, min(1.0, x)))


def slim_ensemble_for_api_store(ens: dict[str, Any] | None) -> dict[str, Any]:
    """Persistable subset of latest_ensemble_by_symbol row for API lookup."""
    if not isinstance(ens, dict):
        return {"entry_quality": {}, "drawdown_stability": {}}
    eq = ens.get("entry_quality")
    dd = ens.get("drawdown_stability")
    return {
        "entry_quality": dict(eq) if isinstance(eq, dict) else {},
        "drawdown_stability": dict(dd) if isinstance(dd, dict) else {},
    }


def build_latest_ensemble_api_map(latest_ensemble_by_symbol: dict[str, Any] | None) -> dict[str, Any]:
    if not latest_ensemble_by_symbol:
        return {}
    out: dict[str, Any] = {}
    for k, v in latest_ensemble_by_symbol.items():
        out[_norm_sym(str(k))] = slim_ensemble_for_api_store(v if isinstance(v, dict) else {})
    return out


def merge_api_quality_fields(symbol: str | None, state: dict[str, Any] | None) -> dict[str, Any]:
    """
    entryQuality: [0,1] from entry_quality_score
    tradeGrade: A+, A, B, C
    positionSize: [0,1] as fraction of portfolio (position_size_pct_portfolio / 100) when present, else 0
    """
    out = default_api_quality_fields()
    if not state:
        return out
    sym = _norm_sym(symbol)
    if not sym:
        return out

    row: dict[str, Any] | None = None
    rc = state.get("runtime_config") or {}
    api_map = rc.get("latest_ensemble_by_symbol_api")
    if isinstance(api_map, dict):
        row = api_map.get(sym)
        if row is None:
            row = api_map.get(sym.replace("-", "/"))

    if row is None:
        ar = state.get("auto_response_snapshot") or {}
        meta = ar.get("meta_allocation") if isinstance(ar.get("meta_allocation"), dict) else {}
        primary = _norm_sym(str(meta.get("symbol", "") or ""))
        if primary and primary == sym:
            ens = ar.get("ensemble")
            if isinstance(ens, dict):
                row = slim_ensemble_for_api_store(ens)

    if row is None or not isinstance(row, dict):
        return out

    eq = row.get("entry_quality") if isinstance(row.get("entry_quality"), dict) else {}
    try:
        score = float(eq.get("entry_quality_score", 0.0) or 0.0)
    except (TypeError, ValueError):
        score = 0.0
    out["entryQuality"] = _clamp01(score)

    grade = str(eq.get("trade_grade") or "").strip().upper()
    valid_grades = {"A+", "A", "B", "C"}
    if grade not in valid_grades:
        grade = "C"
    out["tradeGrade"] = grade

    pos = 0.0
    pct = eq.get("position_size_pct_portfolio")
    if pct is not None:
        try:
            pos = _clamp01(float(pct) / 100.0)
        except (TypeError, ValueError):
            pos = 0.0
    else:
        ps = eq.get("position_sizing") if isinstance(eq.get("position_sizing"), dict) else {}
        pct2 = ps.get("position_size_pct_portfolio")
        if pct2 is not None:
            try:
                pos = _clamp01(float(pct2) / 100.0)
            except (TypeError, ValueError):
                pos = 0.0
    out["positionSize"] = pos

    return out
