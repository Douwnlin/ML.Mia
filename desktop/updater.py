"""Automatic updates from MIA's public GitHub repository.

`desktop/release/update.json` names the newest version and the checksum of `mia-app.zip` beside it. An
update is unpacked next to the installed copy, never over it.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

import requests

from desktop.boot import number

SOURCE = "https://raw.githubusercontent.com/Douwnlin/ML.Mia/paper-trading-hardening/desktop/release/{}"
EVERY = 15 * 60
ALLOWED = re.compile(r"[A-Za-z0-9_\-./]+\.(py|pkl|json|css|js|html|svg|woff2|txt)")
LIMIT = 60_000_000


class UpdateError(Exception):
    pass


def fetch(name: str) -> bytes:
    try:
        r = requests.get(SOURCE.format(name), headers={"Cache-Control": "no-cache"}, timeout=60)
    except requests.RequestException as exc:
        raise UpdateError("GitHub cannot be reached right now.") from exc
    if r.status_code != 200:
        raise UpdateError(f"GitHub answered with error {r.status_code}.")
    if len(r.content) > LIMIT:
        raise UpdateError("The update is too large.")
    return r.content


def unpack(data: bytes, version: str, folder: Path) -> Path:
    target, part = folder / version, folder / "part"
    shutil.rmtree(part, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        if sum(i.file_size for i in files) > LIMIT:
            raise UpdateError("The update is too large.")
        for i in files:
            if not ALLOWED.fullmatch(i.filename) or ".." in i.filename or i.filename.startswith("/"):
                raise UpdateError("The update contains a file that is not allowed.")
        part.mkdir(parents=True)
        z.extractall(part)
    try:
        inside = json.loads((part / "version.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        inside = None
    if inside != version or not (part / "desktop" / "app.py").exists():
        shutil.rmtree(part, ignore_errors=True)
        raise UpdateError("The update is not complete.")
    shutil.rmtree(target, ignore_errors=True)
    part.rename(target)
    return target


class Updater:
    def __init__(self, current: str, base: Path):
        self.current, self.folder = current, base / "updates"
        self.config = base / "updates.json"
        self.message, self.ready = "", threading.Event()
        self._one = threading.Lock()

    # ---- settings
    def available(self) -> bool:
        return bool(os.getenv("MIA_NATIVE"))

    def auto(self) -> bool:
        try:
            return bool(json.loads(self.config.read_text()).get("auto", True))
        except (OSError, ValueError):
            return True

    def set_auto(self, on: bool) -> None:
        self.config.write_text(json.dumps({"auto": on}))

    def state(self) -> dict:
        return {
            "available": self.available(),
            "auto": self.auto(),
            "message": self.message,
            "installing": self.ready.is_set(),
        }

    # ---- work
    def check(self) -> str:
        """Fetches a newer version if there is one. The main program restarts into it."""
        with self._one:
            if self.ready.is_set():
                return self.message
            try:
                self.message = self._check()
            except UpdateError as exc:
                self.message = str(exc)
            except Exception as exc:
                self.message = f"The update did not work: {exc}"
            return self.message

    def _check(self) -> str:
        m = json.loads(fetch("update.json"))
        new = number(m.get("version"))
        if not new or not re.fullmatch(r"[0-9a-f]{64}", m.get("sha256") or ""):
            raise UpdateError("The update list is damaged.")
        if new <= number(self.current):
            return f"MIA is up to date. Checked at {time.strftime('%H:%M')}."
        if int(m.get("native", 1)) > int(os.getenv("MIA_NATIVE", "1")):
            return f"Version {m['version']} needs the new installer. Ask Claude for MIA-Setup."
        if self.failed(m["version"]):
            return f"Version {m['version']} did not start on this computer, so MIA went back to {self.current}."
        data = fetch(f"mia-app.zip?{m['sha256'][:12]}")
        if hashlib.sha256(data).hexdigest() != m["sha256"]:
            raise UpdateError("The download is not complete yet. MIA tries again later.")
        unpack(data, m["version"], self.folder)
        self.ready.set()
        return f"Installing version {m['version']}"

    def failed(self, version: str) -> bool:
        try:
            return json.loads((self.folder / "tries.json").read_text()).get(version, 0) >= 3
        except (OSError, ValueError):
            return False

    def started_well(self) -> None:
        """This copy works: forget its start attempts and remove copies that are older."""
        tries = self.folder / "tries.json"
        try:
            left = {k: v for k, v in json.loads(tries.read_text()).items() if k != self.current}
            tries.write_text(json.dumps(left))
        except (OSError, ValueError):
            pass
        for old in self.folder.glob("*"):
            v = number(old.name)
            if v and v < number(self.current):
                shutil.rmtree(old, ignore_errors=True)

    def run(self) -> None:
        time.sleep(5)
        while not self.ready.is_set():
            if self.available() and self.auto():
                self.check()
            time.sleep(EVERY)
