"""API keys, encrypted for the signed-in Windows user (DPAPI). Never sent back to the screen."""

from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path

NAMES = ("ALPACA_API_KEY", "ALPACA_API_SECRET")
FILE = Path("keys.dat")
COINBASE = Path("coinbase.dat")  # in the LIVE account's folder


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name: str, raw: bytes) -> bytes:
    buf = ctypes.create_string_buffer(raw, len(raw))
    src, out = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    fn = getattr(ctypes.windll.crypt32, name)
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows could not protect the keys")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(out.data, ctypes.c_void_p))


def available() -> bool:
    return sys.platform == "win32"


def write(file: Path, values: dict[str, str]) -> None:
    if not available():
        raise OSError("Saving keys works in the Windows app only")
    file.write_bytes(_dpapi("CryptProtectData", json.dumps(values).encode()))


def read(file: Path) -> dict[str, str] | None:
    """None when nothing is saved or it belongs to another Windows user."""
    if not (available() and file.exists()):
        return None
    try:
        return json.loads(_dpapi("CryptUnprotectData", file.read_bytes()))
    except (OSError, ValueError):
        return None


def save(key: str, secret: str) -> None:
    write(FILE, dict(zip(NAMES, (key, secret))))
    apply()


def clear() -> None:
    FILE.unlink(missing_ok=True)
    for n in NAMES:
        os.environ.pop(n, None)


def apply() -> bool:
    """Load saved keys into this process. False when there are none or they belong to another user."""
    for n, v in (read(FILE) or {}).items():
        if n in NAMES:
            os.environ[n] = v
    return configured()


def configured() -> bool:
    return all(os.getenv(n) for n in NAMES)
