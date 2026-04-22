"""
Persistent learning activity timestamps for GET /api/learning/status (UI cockpit).
No in-memory cache — single SQLite row, updated on trade close / retrain / auto-config.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from core.persistence import get_conn, init_db


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_row(c: sqlite3.Cursor) -> None:
    c.execute(
        """
        INSERT OR IGNORE INTO learning_activity (id, last_trade_processed, last_learning_update,
            last_pwin_trained, last_auto_config, pwin_updated_flag, auto_config_triggered_flag, updated_at)
        VALUES (1, NULL, NULL, NULL, NULL, 0, 0, ?)
        """,
        (_now(),),
    )


def record_trade_processed(timestamp: str | None = None) -> None:
    init_db()
    ts = timestamp or _now()
    conn = get_conn()
    c = conn.cursor()
    _ensure_row(c)
    c.execute(
        """
        UPDATE learning_activity SET
            last_trade_processed = ?,
            last_learning_update = ?,
            updated_at = ?
        WHERE id = 1
        """,
        (ts, ts, _now()),
    )
    conn.commit()
    conn.close()


def record_pwin_retrained() -> None:
    init_db()
    conn = get_conn()
    c = conn.cursor()
    _ensure_row(c)
    now = _now()
    c.execute(
        """
        UPDATE learning_activity SET
            last_pwin_trained = ?,
            last_learning_update = ?,
            pwin_updated_flag = 1,
            updated_at = ?
        WHERE id = 1
        """,
        (now, now, now),
    )
    conn.commit()
    conn.close()


def record_auto_config_run() -> None:
    init_db()
    conn = get_conn()
    c = conn.cursor()
    _ensure_row(c)
    now = _now()
    c.execute(
        """
        UPDATE learning_activity SET
            last_auto_config = ?,
            last_learning_update = ?,
            auto_config_triggered_flag = 1,
            updated_at = ?
        WHERE id = 1
        """,
        (now, now, now),
    )
    conn.commit()
    conn.close()


def clear_transient_flags() -> None:
    """Optional: reset boolean flags after UI read (not used by default)."""
    init_db()
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        UPDATE learning_activity SET pwin_updated_flag = 0, auto_config_triggered_flag = 0 WHERE id = 1
        """
    )
    conn.commit()
    conn.close()


def get_learning_status() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        SELECT last_trade_processed, last_learning_update, last_pwin_trained, last_auto_config,
               pwin_updated_flag, auto_config_triggered_flag, updated_at
        FROM learning_activity WHERE id = 1
        """
    )
    row = c.fetchone()
    conn.close()
    if not row:
        return {
            "lastTradeProcessed": None,
            "lastLearningUpdate": None,
            "lastPwinTrained": None,
            "lastAutoConfig": None,
            "pwinUpdated": False,
            "autoConfigTriggered": False,
            "updatedAt": None,
        }
    return {
        "lastTradeProcessed": row[0],
        "lastLearningUpdate": row[1],
        "lastPwinTrained": row[2],
        "lastAutoConfig": row[3],
        "pwinUpdated": bool(row[4]),
        "autoConfigTriggered": bool(row[5]),
        "updatedAt": row[6],
    }
