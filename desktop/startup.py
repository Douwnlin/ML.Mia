"""Start MIA when the user signs in to Windows (per-user setting, no admin rights)."""

from __future__ import annotations

import os
import sys

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def available() -> bool:
    return sys.platform == "win32" and bool(os.getenv("MIA_EXE"))


def enabled() -> bool:
    if not available():
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            winreg.QueryValueEx(k, "MIA")
            return True
    except OSError:
        return False


def set_enabled(on: bool) -> None:
    if not available():
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "MIA", 0, winreg.REG_SZ, f'"{os.environ["MIA_EXE"]}" --hidden')
        else:
            try:
                winreg.DeleteValue(k, "MIA")
            except OSError:
                pass
