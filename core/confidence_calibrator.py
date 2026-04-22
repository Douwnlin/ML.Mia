"""
Maps raw model confidence toward empirical win frequency (probability calibration).

- Collects (predicted_confidence, win/loss) per trade into 10 bins [0,.1), … [.9,1.0].
- Persists aggregates in SQLite; in-memory mirror for fast reads.
- With enough data, fits isotonic regression on bin centers (weighted); otherwise
  uses per-bin win rate when the bucket has samples; else returns raw (safe fallback).
"""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from typing import Any

import numpy as np

from core.persistence import get_conn
from core.runtime_health import traced

logger = logging.getLogger(__name__)

_NUM_BUCKETS = 10
MIN_TOTAL_SAMPLES = 20
MIN_BUCKET_SAMPLES = 5
ISOTONIC_MIN_TOTAL = 45  # exported for tests / tuning
MISMATCH_MIN_SAMPLES = 12

# mode -> bucket_idx -> {"n", "wins", "sum_raw"}
_mem: dict[str, dict[int, dict[str, float]]] = {}
_loaded_modes: set[str] = set()
_iso_models: dict[str, Any] = {}


def _norm_mode(mode: str | None) -> str:
    m = str(mode or "SIM").strip().upper()
    if m in ("PAPER", "SANDBOX", "SIMULATION"):
        return "SIM"
    if m in ("LIVE", "PROD", "PRODUCTION"):
        return "LIVE"
    return m if m else "SIM"


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def _bucket_index(raw: float) -> int:
    r = _clamp01(raw)
    idx = int(r * _NUM_BUCKETS)
    return min(_NUM_BUCKETS - 1, max(0, idx))


def _empty_mode_buckets() -> dict[int, dict[str, float]]:
    return {i: {"n": 0.0, "wins": 0.0, "sum_raw": 0.0} for i in range(_NUM_BUCKETS)}


def _load_from_db(mode: str) -> None:
    m = _norm_mode(mode)
    buckets = _empty_mode_buckets()
    try:
        conn = get_conn()
        rows = conn.execute(
            "SELECT bucket_idx, n, wins, sum_raw FROM confidence_calibration_bucket WHERE mode = ?",
            (m,),
        ).fetchall()
        conn.close()
        for bid, n, wins, sraw in rows:
            i = int(bid)
            if 0 <= i < _NUM_BUCKETS:
                buckets[i] = {
                    "n": float(n or 0),
                    "wins": float(wins or 0),
                    "sum_raw": float(sraw or 0.0),
                }
    except Exception as exc:
        logger.debug("confidence_calibration load skipped: %s", exc)
    _mem[m] = buckets
    _loaded_modes.add(m)


def _ensure_mode(mode: str) -> str:
    m = _norm_mode(mode)
    if m not in _loaded_modes:
        _load_from_db(m)
    if m not in _mem:
        _mem[m] = _empty_mode_buckets()
    return m


def _persist_bucket(mode: str, idx: int, won: bool, raw: float) -> None:
    win_i = 1 if won else 0
    try:
        conn = get_conn()
        c = conn.cursor()
        c.execute(
            """
            SELECT n, wins, sum_raw FROM confidence_calibration_bucket
            WHERE mode = ? AND bucket_idx = ?
            """,
            (mode, idx),
        )
        row = c.fetchone()
        if row:
            n0, w0, s0 = int(row[0] or 0), int(row[1] or 0), float(row[2] or 0.0)
            c.execute(
                """
                UPDATE confidence_calibration_bucket
                SET n = ?, wins = ?, sum_raw = ?
                WHERE mode = ? AND bucket_idx = ?
                """,
                (n0 + 1, w0 + win_i, s0 + float(raw), mode, idx),
            )
        else:
            c.execute(
                """
                INSERT INTO confidence_calibration_bucket (mode, bucket_idx, n, wins, sum_raw)
                VALUES (?,?,?,?,?)
                """,
                (mode, idx, 1, win_i, float(raw)),
            )
        conn.commit()
        conn.close()
    except Exception as exc:
        logger.debug("confidence_calibration persist skipped: %s", exc)


def _total_n(mode: str) -> int:
    m = _ensure_mode(mode)
    return int(sum(int(_mem[m][i]["n"]) for i in range(_NUM_BUCKETS)))


def _invalidate_iso(mode: str) -> None:
    _iso_models.pop(_norm_mode(mode), None)


def _fit_isotonic(mode: str) -> Any | None:
    m = _ensure_mode(mode)
    if _total_n(m) < ISOTONIC_MIN_TOTAL:
        return None
    if m in _iso_models:
        return _iso_models[m]
    xs = np.array([(i + 0.5) / _NUM_BUCKETS for i in range(_NUM_BUCKETS)], dtype=float)
    ys = np.zeros(_NUM_BUCKETS, dtype=float)
    ws = np.zeros(_NUM_BUCKETS, dtype=float)
    for i in range(_NUM_BUCKETS):
        b = _mem[m][i]
        n = int(b["n"])
        if n <= 0:
            ys[i] = 0.5
            ws[i] = 1e-6
        else:
            ys[i] = float(b["wins"]) / float(n)
            ws[i] = float(n)
    try:
        from sklearn.isotonic import IsotonicRegression

        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        iso.fit(xs, ys, sample_weight=ws)
        _iso_models[m] = iso
        return iso
    except Exception as exc:
        logger.debug("isotonic fit failed (%s); using bin lookup", exc)
        return None


@traced("confidence_calibrator.observe")
def observe(raw_confidence: float, won: bool, mode: str | None = "SIM") -> None:
    """Record one (predicted confidence, outcome) pair; updates memory + DB."""
    m = _ensure_mode(mode or "SIM")
    idx = _bucket_index(raw_confidence)
    b = _mem[m][idx]
    b["n"] += 1.0
    b["wins"] += 1.0 if won else 0.0
    b["sum_raw"] += float(raw_confidence)
    _persist_bucket(m, idx, won, float(raw_confidence))
    _invalidate_iso(m)


def predicted_confidence_from_trade(trade: dict[str, Any]) -> float | None:
    """Extract stored entry-time confidence from a closed trade (if present)."""
    v = trade.get("predicted_confidence")
    if v is not None:
        try:
            return _clamp01(float(v))
        except (TypeError, ValueError):
            pass
    fj = trade.get("features_json")
    parsed: dict[str, Any] = {}
    if isinstance(fj, dict):
        parsed = fj
    elif isinstance(fj, str):
        try:
            import json

            o = json.loads(fj)
            if isinstance(o, dict):
                parsed = o
        except json.JSONDecodeError:
            parsed = {}
    for key in (
        "predicted_confidence",
        "predictedConfidence",
        "confidence_at_entry",
        "confidenceAtEntry",
        "brain_confidence_at_entry",
    ):
        if key in parsed and parsed[key] is not None:
            try:
                return _clamp01(float(parsed[key]))
            except (TypeError, ValueError):
                continue
    return None


def record_calibration_observation_from_trade(trade: dict[str, Any], mode: str | None) -> None:
    """Hook: closed trade → calibration bin update (no-op if confidence unknown)."""
    raw = predicted_confidence_from_trade(trade)
    if raw is None:
        return
    won = float(trade.get("pnl", 0.0) or 0.0) > 0.0
    observe(raw, won, mode=mode)


@traced("confidence_calibrator.calibrate")
def calibrate(raw: float, mode: str | None = "SIM") -> dict[str, Any]:
    """
    Map raw confidence toward empirical success probability.
    Fallback: raw when global or bucket sample counts are too low.
    """
    m = _ensure_mode(mode or "SIM")
    r = _clamp01(raw)
    idx = _bucket_index(r)
    b = _mem[m][idx]
    n_bucket = int(b["n"])
    total = _total_n(m)

    base: dict[str, Any] = {
        "raw": round(r, 6),
        "bucket_index": idx,
        "bucket_samples": n_bucket,
        "total_samples": total,
    }

    if total < MIN_TOTAL_SAMPLES:
        base.update({"calibrated": round(r, 6), "method": "fallback_raw_insufficient_total"})
        return base

    iso = _fit_isotonic(m)
    if iso is not None:
        try:
            yhat = float(iso.predict(np.array([r], dtype=float))[0])
            yhat = _clamp01(yhat)
            base.update(
                {
                    "calibrated": round(yhat, 6),
                    "method": "isotonic",
                }
            )
            return base
        except Exception as exc:
            logger.debug("isotonic predict failed: %s", exc)

    if n_bucket >= MIN_BUCKET_SAMPLES:
        win_rate = float(b["wins"]) / max(1.0, b["n"])
        win_rate = _clamp01(win_rate)
        base.update({"calibrated": round(win_rate, 6), "method": "empirical_bin", "bucket_win_rate": win_rate})
        return base

    base.update({"calibrated": round(r, 6), "method": "fallback_raw_cold_bucket"})
    return base


def calibration_mismatch_error(raw: float, *, min_samples: int = MISMATCH_MIN_SAMPLES) -> dict[str, Any]:
    """Per-bucket miscalibration diagnostic (in-memory + SIM mode default)."""
    m = _ensure_mode("SIM")
    r = _clamp01(raw)
    idx = _bucket_index(r)
    b = _mem[m][idx]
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
    min_samples: int = MISMATCH_MIN_SAMPLES,
) -> tuple[bool, dict[str, Any]]:
    info = calibration_mismatch_error(raw, min_samples=min_samples)
    if info["error"] is None:
        return False, info
    return float(info["error"]) > float(max_error), info


def apply_to_ensemble_confidence(ensemble: dict[str, Any]) -> dict[str, Any]:
    out = dict(ensemble)
    raw = float(out.get("confidence", 0.0) or 0.0)
    mode = str(out.get("execution_mode") or "SIM")
    cal = calibrate(raw, mode=mode)
    out["confidence"] = float(cal["calibrated"])
    out["confidence_calibration"] = cal
    return out


def snapshot(mode: str | None = "SIM") -> dict[str, Any]:
    m = _ensure_mode(mode or "SIM")
    out = []
    for i in range(_NUM_BUCKETS):
        b = _mem[m][i]
        n = int(b["n"])
        wr = float(b["wins"]) / n if n else 0.0
        lo = i / _NUM_BUCKETS
        hi = (i + 1) / _NUM_BUCKETS
        out.append({"bucket": f"{lo:.1f}-{hi:.1f}", "n": n, "win_rate": round(wr, 4)})
    return {"mode": m, "buckets": out, "total_samples": _total_n(m)}


def clear_memory() -> None:
    """Clear in-memory caches (tests); DB rows remain unless clear_calibration_storage."""
    _mem.clear()
    _loaded_modes.clear()
    _iso_models.clear()


def clear_calibration_storage(mode: str | None = None) -> None:
    """Delete persisted buckets (optional mode filter)."""
    try:
        conn = get_conn()
        c = conn.cursor()
        if mode:
            c.execute("DELETE FROM confidence_calibration_bucket WHERE mode = ?", (_norm_mode(mode),))
        else:
            c.execute("DELETE FROM confidence_calibration_bucket")
        conn.commit()
        conn.close()
    except Exception as exc:
        logger.warning("clear_calibration_storage: %s", exc)
    clear_memory()
