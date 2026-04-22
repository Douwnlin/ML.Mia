"""
Agent-runtime learning: P(win) logistic head, RL policy experience, memory buckets,
rotation snapshot, threshold-optimizer status, and closed-trade ingest.

Training rows use `core.learning_features.build_feature_vector_from_closed_trade` (fixed
32-dim layout). Legacy 10-dim P(win) rows are ignored when retraining. Retrain cadence
defaults to cold milestones + every `pwin_retrain_every_n` (≥50) once online.

Public hook: `on_trade_close` → P(win) dataset + optional RL transition (full closes).

Health summaries stay safe (no crashes; degraded when data is thin).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

import numpy as np

from core.persistence import get_conn, load_sim_state
from core.learning_features import (
    MIA_LEARNING_FEATURE_DIM,
    build_feature_vector,
    build_feature_vector_from_closed_trade,
    normalize_feature_row,
)

logger = logging.getLogger(__name__)

MIN_PWIN_SAMPLES_DEGRADED = 30
PWIN_ROW_CAP = 2500
PWIN_RETRAIN_EVERY_N_DEFAULT = 75
FEATURE_DIM = MIA_LEARNING_FEATURE_DIM


def normalize_learning_mode(mode: str | None) -> str:
    m = str(mode or "SIM").strip().upper()
    if m in ("PAPER", "SANDBOX", "SIMULATION"):
        return "SIM"
    if m in ("LIVE", "PROD", "PRODUCTION"):
        return "LIVE"
    return m if m else "SIM"


def _norm_sym(s: str | None) -> str:
    return str(s or "").strip().replace("/", "-") or "UNKNOWN"


def load_pwin_model_coef(mode: str | None) -> tuple[list[float], float] | None:
    m = normalize_learning_mode(mode)
    conn = get_conn()
    c = conn.cursor()
    row = c.execute(
        "SELECT coef_json, intercept, feature_dim FROM agent_pwin_model WHERE mode = ?",
        (m,),
    ).fetchone()
    conn.close()
    if not row:
        return None
    raw_coef, intercept, dim = row[0], float(row[1]), int(row[2] or MIA_LEARNING_FEATURE_DIM)
    if dim != MIA_LEARNING_FEATURE_DIM:
        return None
    try:
        if isinstance(raw_coef, str):
            coef_list = json.loads(raw_coef)
        elif isinstance(raw_coef, (list, tuple)):
            coef_list = list(raw_coef)
        else:
            return None
        coef = [float(x) for x in coef_list]
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if len(coef) != MIA_LEARNING_FEATURE_DIM:
        return None
    return coef, intercept


def predict_pwin_probability(
    *,
    mode: str | None,
    feature_vector: list[float] | None = None,
    entry_quality: float = 0.0,
    predicted_regime: str | None = None,
    strategy: str = "EXTERNAL",
    volatility_proxy: float = 0.0,
    drawdown_proxy: float = 0.0,
    stability_proxy: float = 0.5,
) -> float:
    """
    P(win) in [0,1] from persisted logistic model; 0.5 when missing or degraded.
    Never raises.
    """
    try:
        loaded = load_pwin_model_coef(mode)
        if feature_vector is not None and len(feature_vector) == MIA_LEARNING_FEATURE_DIM:
            x = np.array(feature_vector, dtype=float)
        else:
            x = np.array(
                build_feature_vector(
                    {
                        "entry_quality_score": entry_quality,
                        "predicted_regime": predicted_regime,
                        "strategy": strategy,
                        "volatility_proxy": volatility_proxy,
                        "drawdown_at_entry": drawdown_proxy,
                        "system_stability_at_entry": stability_proxy,
                    }
                ),
                dtype=float,
            )
        if loaded is None:
            return 0.5
        coef, b = loaded
        z = float(x @ np.array(coef, dtype=float) + b)
        z = float(max(-25.0, min(25.0, z)))
        p = 1.0 / (1.0 + np.exp(-z))
        return float(max(0.0, min(1.0, p)))
    except Exception as exc:
        logger.debug("predict_pwin_probability fallback: %s", exc)
        return 0.5


def trade_feature_vector(trade: dict[str, Any]) -> list[float]:
    """Entry-causal features only (no post-trade MFE/MAE) for P(win)."""
    return build_feature_vector_from_closed_trade(trade)


def _pwin_row_count(mode: str) -> int:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM agent_pwin_rows WHERE mode = ?", (normalize_learning_mode(mode),))
    row = c.fetchone()
    conn.close()
    return int(row[0]) if row else 0


def _append_pwin_row(mode: str, trade: dict[str, Any]) -> None:
    m = normalize_learning_mode(mode)
    win = 1 if float(trade.get("pnl", 0.0) or 0.0) > 0.0 else 0
    feat = trade_feature_vector(trade)
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT INTO agent_pwin_rows (mode, win, features_json, created_at) VALUES (?,?,?,?)",
        (m, win, json.dumps(feat), now),
    )
    c.execute("SELECT COUNT(*) FROM agent_pwin_rows WHERE mode = ?", (m,))
    cnt_row = c.fetchone()
    cnt = int(cnt_row[0]) if cnt_row else 0
    excess = cnt - PWIN_ROW_CAP
    if excess > 0:
        c.execute(
            """
            DELETE FROM agent_pwin_rows WHERE id IN (
                SELECT id FROM agent_pwin_rows WHERE mode = ? ORDER BY id ASC LIMIT ?
            )
            """,
            (m, excess),
        )
    conn.commit()
    conn.close()


def _load_pwin_xy(mode: str) -> tuple[np.ndarray, np.ndarray]:
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT win, features_json FROM agent_pwin_rows
        WHERE mode = ? ORDER BY id DESC LIMIT ?
        """,
        (normalize_learning_mode(mode), PWIN_ROW_CAP),
    ).fetchall()
    conn.close()
    if len(rows) < 2:
        return np.zeros((0, MIA_LEARNING_FEATURE_DIM)), np.zeros((0,))
    xs: list[list[float]] = []
    ys: list[float] = []
    for r in reversed(rows):
        raw = json.loads(r[1])
        if isinstance(raw, list) and len(raw) == 10:
            continue
        feat = normalize_feature_row(raw)
        if feat is None:
            continue
        xs.append(feat)
        ys.append(float(int(r[0])))
    if len(xs) < 2:
        return np.zeros((0, MIA_LEARNING_FEATURE_DIM)), np.zeros((0,))
    X = np.array(xs, dtype=float)
    y = np.array(ys, dtype=float)
    return X, y


def _train_and_store_pwin(mode: str) -> None:
    m = normalize_learning_mode(mode)
    X, y = _load_pwin_xy(m)
    n = int(X.shape[0])
    now = datetime.now(timezone.utc).isoformat()
    if n < 2:
        conn = get_conn()
        c = conn.cursor()
        c.execute("DELETE FROM agent_pwin_model WHERE mode = ?", (m,))
        conn.commit()
        conn.close()
        return

    try:
        from sklearn.linear_model import LogisticRegression

        clf = LogisticRegression(
            max_iter=400,
            class_weight="balanced",
            solver="lbfgs",
            random_state=42,
        )
        clf.fit(X, y)
        coef = clf.coef_[0].astype(float)
        intercept = float(clf.intercept_[0])
        p = clf.predict_proba(X)[:, 1]
    except Exception as exc:
        logger.warning("P(win) sklearn train failed (%s); numpy fallback", exc)
        w = np.zeros(MIA_LEARNING_FEATURE_DIM)
        b = 0.0
        lr = 0.15
        for _ in range(600):
            z = X @ w + b
            z = np.clip(z, -25.0, 25.0)
            pred = 1.0 / (1.0 + np.exp(-z))
            err = pred - y
            gw = (X.T @ err) / n + 1e-4 * w
            gb = float(np.mean(err))
            w -= lr * gw
            b -= lr * gb
        coef = w
        intercept = b
        z = X @ w + b
        z = np.clip(z, -25.0, 25.0)
        p = 1.0 / (1.0 + np.exp(-z))

    yhat = (p >= 0.5).astype(float)
    acc = float(np.mean(yhat == y)) if n else 0.0
    brier = float(np.mean((p - y) ** 2)) if n else 0.0

    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO agent_pwin_model (
            mode, coef_json, intercept, feature_dim, sample_count, accuracy, brier, last_trained_at
        ) VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(mode) DO UPDATE SET
            coef_json = excluded.coef_json,
            intercept = excluded.intercept,
            feature_dim = excluded.feature_dim,
            sample_count = excluded.sample_count,
            accuracy = excluded.accuracy,
            brier = excluded.brier,
            last_trained_at = excluded.last_trained_at
        """,
        (
            m,
            json.dumps([float(x) for x in coef.tolist()]),
            intercept,
            MIA_LEARNING_FEATURE_DIM,
            n,
            acc,
            brier,
            now,
        ),
    )
    conn.commit()
    conn.close()
    try:
        from core.learning_visibility import record_pwin_retrained

        record_pwin_retrained()
    except Exception:
        pass


def _upsert_memory_bucket(mode: str, trade: dict[str, Any]) -> None:
    m = normalize_learning_mode(mode)
    strat = str(trade.get("strategy") or "UNKNOWN").strip() or "UNKNOWN"
    sym = _norm_sym(trade.get("symbol"))
    reg = str(trade.get("market_regime") or trade.get("scenario") or "TREND").strip().upper() or "TREND"
    pnl = float(trade.get("pnl", 0.0) or 0.0)
    w = 1 if pnl > 0 else 0
    mfe = float(trade.get("mfe_pct") or 0.0)
    mae = float(trade.get("mae_pct") or 0.0)
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO agent_learning_buckets (
            mode, strategy, symbol, regime, trades, wins, pnl_sum, mfe_sum, mae_sum, last_updated
        ) VALUES (?,?,?,?,1,?,?,?,?,?)
        ON CONFLICT(mode, strategy, symbol, regime) DO UPDATE SET
            trades = agent_learning_buckets.trades + 1,
            wins = agent_learning_buckets.wins + excluded.wins,
            pnl_sum = agent_learning_buckets.pnl_sum + excluded.pnl_sum,
            mfe_sum = agent_learning_buckets.mfe_sum + excluded.mfe_sum,
            mae_sum = agent_learning_buckets.mae_sum + excluded.mae_sum,
            last_updated = excluded.last_updated
        """,
        (m, strat.lower(), sym, reg, w, pnl, mfe, mae, now),
    )
    conn.commit()
    conn.close()


def get_pwin_model_summary(mode: str | None) -> dict[str, Any]:
    """Agent contract: accuracy, brier, sampleCount, lastTrainedAt + status."""
    m = normalize_learning_mode(mode)
    conn = get_conn()
    c = conn.cursor()
    row = c.execute(
        "SELECT sample_count, accuracy, brier, last_trained_at FROM agent_pwin_model WHERE mode = ?",
        (m,),
    ).fetchone()
    conn.close()
    if not row:
        return {
            "accuracy": 0.0,
            "brier": 0.0,
            "sampleCount": 0,
            "lastTrainedAt": None,
            "status": "degraded",
        }
    n, acc, brier, ts = int(row[0]), float(row[1]), float(row[2]), row[3]
    return {
        "accuracy": round(acc, 6),
        "brier": round(brier, 6),
        "sampleCount": n,
        "lastTrainedAt": ts if ts else None,
        "status": "degraded" if n < MIN_PWIN_SAMPLES_DEGRADED else "online",
    }


def get_memory_by_mode(mode: str | None) -> dict[str, Any]:
    m = normalize_learning_mode(mode)
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        "SELECT trades FROM agent_learning_buckets WHERE mode = ?",
        (m,),
    ).fetchall()
    conn.close()
    total_buckets = len(rows)
    populated = sum(1 for (t,) in rows if int(t or 0) > 0)
    total_trades = sum(int(t or 0) for (t,) in rows)
    return {
        "totalBuckets": total_buckets,
        "populatedBuckets": populated,
        "totalTrades": total_trades,
        "status": "online" if total_trades > 0 else "degraded",
    }


def get_memory_detail(mode: str | None) -> dict[str, Any]:
    """GET /api/learning/memory — aggregates + bucket rows."""
    base = get_memory_by_mode(mode)
    m = normalize_learning_mode(mode)
    conn = get_conn()
    c = conn.cursor()
    rows = c.execute(
        """
        SELECT strategy, symbol, regime, trades, wins, pnl_sum, last_updated
        FROM agent_learning_buckets WHERE mode = ? ORDER BY trades DESC LIMIT 500
        """,
        (m,),
    ).fetchall()
    conn.close()
    buckets = [
        {
            "strategy": r[0],
            "symbol": r[1],
            "regime": r[2],
            "trades": int(r[3] or 0),
            "wins": int(r[4] or 0),
            "pnlSum": float(r[5] or 0.0),
            "lastUpdated": r[6],
        }
        for r in rows
    ]
    out = dict(base)
    out["buckets"] = buckets
    return out


def force_retrain_pwin_model(mode: str | None) -> dict[str, Any]:
    """POST /api/learning/pwin-model/retrain — refit logistic head from SQLite rows."""
    m = normalize_learning_mode(mode)
    _train_and_store_pwin(m)
    return get_pwin_model_summary(m)


def get_rotation_snapshot(mode: str | None) -> dict[str, Any]:
    """Uses persisted sim state + runtime_config asset_rotation."""
    _ = normalize_learning_mode(mode)
    st = load_sim_state() or {}
    rc = st.get("runtime_config") if isinstance(st.get("runtime_config"), dict) else {}
    ar = rc.get("asset_rotation") if isinstance(rc.get("asset_rotation"), dict) else {}
    enabled = bool(rc.get("asset_rotation_enabled", False)) and bool(ar.get("enabled", True))
    eligible = list(ar.get("active_symbols") or [])
    if not eligible and isinstance(ar.get("ranked"), list):
        eligible = [str(x.get("symbol")) for x in ar["ranked"][:8] if x.get("symbol")]
    return {
        "eligibleAssets": eligible,
        "lastUpdated": ar.get("updated_at"),
        "enabled": enabled,
        "status": "degraded" if enabled and len(eligible) == 0 else "online",
    }


def get_threshold_optimizer_status(runtime_config: dict[str, Any] | None = None) -> dict[str, Any]:
    rc = dict(runtime_config or {})
    if not rc and load_sim_state():
        rc = dict((load_sim_state() or {}).get("runtime_config") or {})
    to = rc.get("threshold_optimizer") if isinstance(rc.get("threshold_optimizer"), dict) else {}
    last_by = dict(to.get("lastRunByMode") or {})
    if rc.get("auto_config_metrics") and isinstance(rc.get("auto_config_metrics"), dict):
        lr = rc["auto_config_metrics"].get("lastRunAt")
        if lr:
            last_by["autoConfig"] = lr
    interval = int(to.get("intervalMs") or 300_000)
    return {
        "lastRunByMode": last_by,
        "intervalMs": interval,
        "status": "online",
    }


def run_agent_learning_closed_trade(
    trade: dict[str, Any],
    *,
    mode: str | None,
    full_close: bool,
    runtime_config: dict[str, Any],
) -> dict[str, Any]:
    """
    On closed trade: memory (full round-trip), P(win) row + retrain, threshold timestamps,
    rotation is fed indirectly via DB trades on next sim tick.
    """
    rc = dict(runtime_config or {})
    m = normalize_learning_mode(mode)
    ex_mode = str(trade.get("execution_mode") or m).strip().upper()
    if ex_mode in ("SANDBOX", "PAPER"):
        ex_mode = "SIM"
    use_mode = normalize_learning_mode(ex_mode)

    try:
        if full_close:
            _upsert_memory_bucket(use_mode, trade)
        from core.confidence_calibrator import record_calibration_observation_from_trade

        record_calibration_observation_from_trade(trade, use_mode)
        from core.strategy_agent_performance import record_agent_outcome_from_closed_trade

        record_agent_outcome_from_closed_trade(trade, use_mode)
        try:
            from core.learning_visibility import record_trade_processed

            record_trade_processed(
                str(trade.get("timestamp") or "") or None,
            )
        except Exception:
            pass
        _append_pwin_row(use_mode, trade)
        n_rows = _pwin_row_count(use_mode)
        retrain_every = max(50, int(rc.get("pwin_retrain_every_n", PWIN_RETRAIN_EVERY_N_DEFAULT)))
        if n_rows >= 2:
            if n_rows < MIN_PWIN_SAMPLES_DEGRADED:
                if n_rows in (2, 10, 20) or n_rows == MIN_PWIN_SAMPLES_DEGRADED - 1:
                    _train_and_store_pwin(use_mode)
            elif n_rows % retrain_every == 0 or n_rows == MIN_PWIN_SAMPLES_DEGRADED:
                _train_and_store_pwin(use_mode)
        if full_close:
            from core.rl_policy import ingest_closed_trade_for_rl, maybe_train_rl_policy

            ingest_closed_trade_for_rl(trade, use_mode)
            rc = maybe_train_rl_policy(rc, use_mode)
    except Exception as exc:
        logger.exception("agent_learning ingest failed: %s", exc)

    to = dict(rc.get("threshold_optimizer") or {})
    lrm = dict(to.get("lastRunByMode") or {})
    lrm[use_mode] = datetime.now(timezone.utc).isoformat()
    to["lastRunByMode"] = lrm
    to["intervalMs"] = int(to.get("intervalMs") or 300_000)
    rc["threshold_optimizer"] = to

    # TP/SL learning touch: agents read metrics from auto_config / tpsl elsewhere
    tpsl = dict(rc.get("tpsl_learning_touch") or {})
    tpsl[use_mode] = datetime.now(timezone.utc).isoformat()
    tpsl["lastTradeAt"] = trade.get("timestamp")
    rc["tpsl_learning_touch"] = tpsl

    return rc


def on_trade_close(
    trade: dict[str, Any],
    *,
    mode: str | None,
    full_close: bool,
    runtime_config: dict[str, Any],
) -> dict[str, Any]:
    """
    Public hook: closed trade → P(win) row (+ periodic retrain) and RL experience.
    Only full closes should set full_close=True for memory buckets / RL episodes.
    """
    return run_agent_learning_closed_trade(
        trade, mode=mode, full_close=full_close, runtime_config=runtime_config
    )


# --- Aliases for agent naming conventions (TypeScript interop) ---


def getPwinModelSummary(mode: str | None) -> dict[str, Any]:
    return get_pwin_model_summary(mode)


def getMemoryByMode(mode: str | None) -> dict[str, Any]:
    return get_memory_by_mode(mode)


def getRotationSnapshot(mode: str | None) -> dict[str, Any]:
    return get_rotation_snapshot(mode)


def getThresholdOptimizerStatus(runtime_config: dict[str, Any] | None = None) -> dict[str, Any]:
    return get_threshold_optimizer_status(runtime_config)
