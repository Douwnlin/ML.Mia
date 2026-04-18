import json
import sqlite3
from pathlib import Path

DB_PATH = Path("runtime/mia.db")
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def _conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)


def init_ui_db():
    conn = _conn()
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS ui_layout (
        user_id TEXT PRIMARY KEY,
        layout_json TEXT NOT NULL,
        enabled_json TEXT NOT NULL,
        updated_at TEXT
    )
    """)

    conn.commit()
    conn.close()


def load_ui_config(user_id: str):
    init_ui_db()
    conn = _conn()
    c = conn.cursor()

    row = c.execute(
        "SELECT layout_json, enabled_json FROM ui_layout WHERE user_id=?",
        (user_id,)
    ).fetchone()

    conn.close()

    if not row:
        return [], {}

    layout = json.loads(row[0]) if row[0] else []
    enabled = json.loads(row[1]) if row[1] else {}
    return layout, enabled


def save_ui_config(user_id: str, layout, enabled, updated_at: str = ""):
    init_ui_db()
    conn = _conn()
    c = conn.cursor()

    c.execute("""
    INSERT INTO ui_layout (user_id, layout_json, enabled_json, updated_at)
    VALUES (?, ?, ?, ?)
    ON CONFLICT(user_id) DO UPDATE SET
        layout_json=excluded.layout_json,
        enabled_json=excluded.enabled_json,
        updated_at=excluded.updated_at
    """, (user_id, json.dumps(layout), json.dumps(enabled), updated_at))

    conn.commit()
    conn.close()
