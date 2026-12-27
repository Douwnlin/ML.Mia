"""One copy a day of MIA's trades, settings and learned models, and the way back if the database is damaged."""

from __future__ import annotations

import re
import shutil
import sqlite3
import time
from pathlib import Path

DB, FOLDER = Path("runtime") / "mia.db", Path("runtime") / "backups"
EXTRA = (Path("runtime") / "models" / "swing_model.pkl", Path("runtime") / "models" / "swing_model_funds.pkl", Path("runtime") / "learning.json")
KEEP = 14
_done: str | None = None


def healthy(file: Path) -> bool:
    """False only if the file is really damaged; a busy or missing database is not damage."""
    if not file.exists():
        return True
    conn = sqlite3.connect(file, timeout=15.0)
    try:
        return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except sqlite3.OperationalError:
        return True
    except sqlite3.DatabaseError:
        return False
    finally:
        conn.close()


def _days() -> list[Path]:
    """Finished backups, newest first."""
    if not FOLDER.exists():
        return []
    return sorted((p for p in FOLDER.iterdir() if re.fullmatch(r"\d{4}-\d\d-\d\d", p.name)), reverse=True)


def make(day: str) -> Path:
    """The folder gets its final name only when the copy is complete and readable."""
    part = FOLDER / f"{day}.part"
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    source, copy = sqlite3.connect(DB, timeout=15.0), sqlite3.connect(part / DB.name)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    if not healthy(part / DB.name):
        raise RuntimeError("the copy cannot be read")
    for f in EXTRA:
        if f.exists():
            shutil.copy2(f, part / f.name)
    part.rename(FOLDER / day)
    for old in _days()[KEEP:]:
        shutil.rmtree(old, ignore_errors=True)
    return FOLDER / day


def tick(now: float | None = None) -> None:
    """Called by the trading loops every round; never stops trading."""
    global _done
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if _done == day:
        return
    _done = day
    try:
        if DB.exists() and not (FOLDER / day).exists():
            make(day)
    except Exception as exc:
        from core.logger import log_event  # opens the database, which `repair` must check first

        log_event(f"Backup failed: {exc}", "WARNING")


def repair() -> str | None:
    """Before the paper account opens: replace a damaged database by the newest good copy. Returns its day."""
    if healthy(DB):
        return None
    good = next((d for d in _days() if (d / DB.name).exists() and healthy(d / DB.name)), None)
    if good is None:
        return None  # nothing to go back to: leave everything as it is
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for end in ("", "-wal", "-shm"):
        f = DB.with_name(DB.name + end)
        if f.exists():
            f.rename(DB.with_name(f"damaged-{stamp}.db{end}"))
    shutil.copy2(good / DB.name, DB)
    return good.name
