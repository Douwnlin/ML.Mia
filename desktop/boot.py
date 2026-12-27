"""Installed as mia_start.py. Runs the newest copy of MIA: the installed one or one from an update.

A copy that failed to start three times in a row is skipped, so a bad update cannot lock the user out.
Only this file, Electron and the bundled Python need the installer; everything else can come as an update.
"""

import json
import os
import re
import sys
from pathlib import Path

NATIVE = 2  # what the installed Python and libraries can run; an update may ask for more


def number(text):
    return tuple(int(x) for x in text.split(".")) if re.fullmatch(r"\d+\.\d+\.\d+", text or "") else None


def meta(folder):
    try:
        m = json.loads((folder / "version.json").read_text("utf-8"))
        return number(m["version"]), int(m.get("native", 1))
    except Exception:
        return None, 0


def pick(here, base):
    best, version = here, meta(here)[0] or (0, 0, 0)
    tries_file = base / "updates" / "tries.json"
    try:
        tries = json.loads(tries_file.read_text())
    except Exception:
        tries = {}
    for folder in (base / "updates").glob("*"):
        v, native = meta(folder)
        if v and folder.name == ".".join(map(str, v)) and v > version and native <= NATIVE and tries.get(folder.name, 0) < 3:
            best, version = folder, v
    if best != here:
        try:
            tries_file.write_text(json.dumps({**tries, best.name: tries.get(best.name, 0) + 1}))
        except OSError:
            pass
    return best


if __name__ == "__main__":
    installed = Path(__file__).resolve().parent
    if os.environ.get("MIA_APP"):  # the LIVE process runs the same copy as the program that started it
        root = Path(os.environ["MIA_APP"])
    else:
        root = pick(installed, Path(os.environ.get("MIA_DATA") or Path(os.environ["LOCALAPPDATA"]) / "MIA"))
        os.environ["MIA_APP"] = str(root)
    os.environ["MIA_NATIVE"] = str(NATIVE)
    sys.path.insert(0, str(root))
    from desktop.app import start

    raise SystemExit(start())
