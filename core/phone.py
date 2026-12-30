"""
Messages to the user's phone through the free ntfy app. Off until the user switches it on.

Whoever knows the channel name can read the messages, so the name is random and no message holds an amount, a
coin or a key. "MIA is offline" is sent ahead for later and moved on every hour: if MIA stops moving it, it arrives.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
import urllib.request
from pathlib import Path

SERVER = "https://ntfy.sh"
FILE = Path("phone.json")
AGAIN, HOURLY, SILENT = 86400.0, 3600.0, "26h"
_told: dict[str, float] = {}
_moved = 0.0


def _settings() -> dict:
    for f in (FILE, Path("..") / FILE):  # the LIVE account runs in a folder below
        try:
            return json.loads(f.read_text())
        except (OSError, ValueError):
            continue
    return {}


def _account() -> str:
    return "live" if Path.cwd().name == "live" else "sim"


def channel() -> str | None:
    s = _settings()
    return s.get("channel") if s.get("on") else None


def switch(on: bool) -> dict:
    letters = "abcdefghjkmnpqrstuvwxyz23456789"
    name = _settings().get("channel") or "mia-" + "-".join("".join(secrets.choice(letters) for _ in range(5)) for _ in range(3))
    if not on:
        offline_soon(cancel=True)
    FILE.write_text(json.dumps({"on": on, "channel": name}))
    return {"on": on, "channel": name}


def state() -> dict:
    s = _settings()
    return {"on": bool(s.get("on")), "channel": s.get("channel") if s.get("on") else None}


def send(title: str, text: str, *, urgent: bool = False, slot: str = "", later: str = "", cancel: bool = False) -> None:
    """Raises when the message could not be handed over."""
    name = channel()
    if not name:
        return
    head = {"Title": title, "Priority": "high" if urgent else "default", **({"In": later} if later else {})}
    url = f"{SERVER}/{name}" + (f"/{slot}" if slot else "")
    req = urllib.request.Request(url, data=None if cancel else text.encode(), headers={} if cancel else head, method="DELETE" if cancel else "POST")
    with urllib.request.urlopen(req, timeout=15):
        pass


def _quietly(*args, **kw) -> None:
    def go() -> None:
        try:
            send(*args, **kw)
        except Exception as exc:
            from core.logger import log_event

            log_event(f"Phone message not sent: {exc}", "WARNING")

    if channel():
        threading.Thread(target=go, daemon=True).start()


def tell(what: str, text: str, now: float | None = None) -> None:
    """One message per kind of problem and day. Never slows trading down."""
    now = time.time() if now is None else now
    if channel() and now - _told.get(what, -AGAIN) >= AGAIN:
        _told[what] = now
        _quietly(f"MIA {_account().upper()}", text, urgent=True)


def offline_soon(cancel: bool = False, now: float | None = None) -> None:
    """Called every round while MIA trades."""
    global _moved
    now = time.time() if now is None else now
    slot = f"offline-{_account()}"
    if cancel:
        _moved = 0.0
        _quietly("", "", slot=slot, cancel=True)
    elif channel() and now - _moved >= HOURLY:
        _moved = now
        _quietly(f"MIA {_account().upper()}", "MIA has not checked the markets for a day. Is the computer on?", slot=slot, later=SILENT)
