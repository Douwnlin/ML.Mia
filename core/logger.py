import os
from datetime import datetime
from threading import Lock

from core.alert_rules import should_alert
from core.persistence import (
    clear_alerts_table,
    clear_logs_table,
    insert_alert,
    insert_log,
    load_alerts as load_alerts_db,
    load_logs as load_logs_db,
)


_logs: list[dict] = []
_alerts: list[dict] = []
_lock = Lock()
_log_dedupe_ts: dict[str, float] = {}
_LOG_DEDUPE_WINDOW_SEC = 10.0


def send_alert(event: dict) -> None:
    try:
        insert_alert(
            message=str(event.get("message", "")),
            level=str(event.get("level", "INFO")),
            meta=event.get("meta", {}),
            timestamp=str(event.get("time", "")),
            max_rows=2000,
        )
    except Exception:
        with _lock:
            _alerts.append(event)
            if len(_alerts) > 2000:
                del _alerts[0]


def log_event(message: str, level: str = "INFO", meta: dict | None = None) -> None:
    safe_level = str(level or "INFO").upper()
    if safe_level in {"WARNING", "ERROR", "CRITICAL"}:
        import time as _time

        _key = f"{safe_level}:{str(message)[:160]}"
        _now = _time.time()
        with _lock:
            _last = float(_log_dedupe_ts.get(_key, 0.0))
            if _now - _last < _LOG_DEDUPE_WINDOW_SEC:
                return
            _log_dedupe_ts[_key] = _now
            if len(_log_dedupe_ts) > 500:
                for _k in list(_log_dedupe_ts.keys())[:200]:
                    _log_dedupe_ts.pop(_k, None)
    entry = {
        "time": datetime.now().strftime("%H:%M:%S"),
        "message": str(message),
        "level": safe_level,
        "meta": meta or {},
    }
    persisted = False
    try:
        insert_log(message=entry["message"], level=entry["level"], timestamp=entry["time"], max_rows=5000)
        persisted = True
    except Exception:
        persisted = False
    with _lock:
        if not persisted:
            _logs.append(entry)
        if len(_logs) > 5000:
            del _logs[0]
    if should_alert(entry):
        send_alert(entry)

    if os.getenv("TELEGRAM_FORWARD_LOGS", "").strip().lower() in ("1", "true", "yes"):
        if safe_level in {"WARNING", "ERROR", "CRITICAL"}:
            try:
                from core.telegram_notify import send_telegram_message

                send_telegram_message(f"[{safe_level}] {entry['message']}")
            except Exception:
                pass


def get_logs(limit: int = 100) -> list[dict]:
    safe_limit = max(1, min(int(limit), 5000))
    try:
        rows = load_logs_db(limit=safe_limit)
        if rows:
            return rows
    except Exception:
        pass
    with _lock:
        return list(_logs[-safe_limit:])


def get_alerts(limit: int = 100) -> list[dict]:
    safe_limit = max(1, min(int(limit), 2000))
    try:
        rows = load_alerts_db(limit=safe_limit)
        if rows:
            return rows
    except Exception:
        pass
    with _lock:
        return list(_alerts[-safe_limit:])


def clear_logs() -> None:
    try:
        clear_logs_table()
    except Exception:
        pass
    with _lock:
        _logs.clear()


def clear_alerts() -> None:
    try:
        clear_alerts_table()
    except Exception:
        pass
    with _lock:
        _alerts.clear()
