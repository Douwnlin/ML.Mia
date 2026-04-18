"""
Maps raw model confidence to calibrated confidence using historical bucket win rates.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from core.runtime_health import traced

_NUM_BUCKETS = 10
# bucket_idx -> {"n": int, "wins": int, "sum_raw": float}
_buckets: dict[int, dict[str, float]] = defaultdict(lambda: {"n": 0.0, "wins": 0.0, "sum_raw": 0.0})


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def _bucket_index(raw: float) -> int:
    r = _clamp01(raw)
    idx = int(r * _NUM_BUCKETS)
    return min(_NUM_BUCKETS - 1, max(0, idx))


@traced("confidence_calibrator.observe")
def observe(raw_confidence: float, won: bool) -> None:
    idx = _bucket_index(raw_confidence)
    b = _buckets[idx]
    b["n"] += 1.0
    b["wins"] += 1.0 if won else 0.0
    b["sum_raw"] += float(raw_confidence)


def calibration_mismatch_error(raw: float, *, min_samples: int = 12) -> dict[str, Any]:
    """
    Per-bucket miscalibration: |raw_confidence − empirical_win_rate| when the bucket has history.
    Large values mean the model is over/under-confident vs realized outcomes (reject early).
    """
    r = _clamp01(raw)
    idx = _bucket_index(r)
    b = _buckets[idx]
    n = int(b["n"])
    if n < int(min_samples):
        return {
            "error": None,
            "raw": round(r, 4),
            "bucket_index": idx,
            "bucket_n": n,
            "bucket_win_rate": None,
            "min_samples": int(min_samples),
        }
    win_rate = float(b["wins"]) / max(1.0, b["n"])
    err = abs(r - win_rate)
    return {
        "error": round(err, 4),
        "raw": round(r, 4),
        "bucket_index": idx,
        "bucket_n": n,
        "bucket_win_rate": round(win_rate, 4),
        "min_samples": int(min_samples),
    }


def should_reject_for_calibration_error(
    raw: float,
    max_error: float,
    *,
    min_samples: int = 12,
) -> tuple[bool, dict[str, Any]]:
    """True if miscalibration exceeds max_error and the bucket has enough samples."""
    info = calibration_mismatch_error(raw, min_samples=min_samples)
    if info["error"] is None:
        return False, info
    return float(info["error"]) > float(max_error), info


@traced("confidence_calibrator.calibrate")
def calibrate(raw: float) -> dict[str, float]:
    """
    calibrated = raw * reliability_factor
    reliability_factor ≈ (empirical win rate in bucket) / (midpoint of bucket), capped.
    """
    r = _clamp01(raw)
    idx = _bucket_index(r)
    b = _buckets[idx]
    n = int(b["n"])
    if n < 5:
        return {"raw": round(r, 4), "calibrated": round(r * 0.92, 4), "reliability_factor": 0.92}

    win_rate = float(b["wins"]) / max(1.0, b["n"])
    bucket_mid = (idx + 0.5) / _NUM_BUCKETS
    denom = max(0.08, bucket_mid)
    reliability = _clamp01(win_rate / denom)
    reliability = max(0.55, min(1.12, reliability))
    calibrated = _clamp01(r * reliability)
    return {
        "raw": round(r, 4),
        "calibrated": round(calibrated, 4),
        "reliability_factor": round(reliability, 4),
        "bucket_win_rate": round(win_rate, 4),
        "bucket_samples": n,
    }


def apply_to_ensemble_confidence(ensemble: dict[str, Any]) -> dict[str, Any]:
    out = dict(ensemble)
    raw = float(out.get("confidence", 0.0) or 0.0)
    cal = calibrate(raw)
    out["confidence"] = float(cal["calibrated"])
    out["confidence_calibration"] = cal
    return out


def snapshot() -> dict[str, Any]:
    out = []
    for i in range(_NUM_BUCKETS):
        b = _buckets[i]
        n = int(b["n"])
        wr = float(b["wins"]) / n if n else 0.0
        lo = i / _NUM_BUCKETS
        hi = (i + 1) / _NUM_BUCKETS
        out.append(
            {
                "bucket": f"{lo:.1f}-{hi:.1f}",
                "n": n,
                "win_rate": round(wr, 4),
            }
        )
    return {"buckets": out}


def clear_memory() -> None:
    _buckets.clear()
