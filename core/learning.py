"""
Self-learning: once a month MIA fits its models again on the newest prices and examines each learned part.

A part is used only if it would have helped in the last year, a year it had not seen (`exam`). A part that
fails is switched off until the next exam. The trend rules never depend on any of this. A new model that
looks wrong is rejected and the previous one stays. Works without the desktop app:

    python -m core.learning          # learn now, in the current data folder
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from core.markets import CRYPTO, FUND, MarketType
from core.swing_engine import FUND_MODEL_PATH, MODEL_PATH, load_swing_model

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
FOLDER = Path("runtime") / "models"
LOG = Path("runtime") / "learning.json"
EVERY_DAYS, RETRY_HOURS, KEEP = 30, 24, 60
RULES = 2  # raise when the exam changes: MIA then learns again soon after the update
_child: subprocess.Popen | None = None
_first_call: float | None = None


def _bundled(kind: str) -> Path:
    return FUND_MODEL_PATH if kind == FUND.name else MODEL_PATH


def learned_path(kind: str) -> Path:
    return FOLDER / _bundled(kind).name


def current_model(kind: str) -> tuple[Path, float | None]:
    """The model file to use: what MIA learned itself, or the one it came with."""
    p = learned_path(kind)
    p = p if p.exists() else _bundled(kind)
    return p, p.stat().st_mtime if p.exists() else None


def load_current(kind: str) -> dict[str, Any] | None:
    """A learned file that cannot be read, for example after an update of the libraries, falls back."""
    path, _ = current_model(kind)
    model = load_swing_model(path)
    return model if model is not None or path == _bundled(kind) else load_swing_model(_bundled(kind))


def history() -> list[dict[str, Any]]:
    try:
        return json.loads(LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _record(entry: dict[str, Any]) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    part = LOG.with_suffix(".part")
    part.write_text(json.dumps([*history(), {"at": time.time(), "rules": RULES, **entry}][-KEEP:]), encoding="utf-8")
    for left in range(40, -1, -1):  # Windows refuses while another program reads the file
        try:
            part.replace(LOG)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.05)


def doubts(new: dict[str, Any], old: dict[str, Any] | None, study: Any) -> str | None:
    """Why a freshly fitted model must not be used, or None."""
    from core.ml.risk_model import predict_annual_vol

    if old and new["rows"] < 0.5 * float(old.get("rows") or 0):
        return "far fewer prices than last time"
    ratios = []
    for k in study.inputs.values():
        x = k.vol_x.dropna().tail(30)
        if len(x):
            ratios += list(predict_annual_vol(new["vol"], x) / k.trailing_vol.reindex(x.index).to_numpy())
    if not ratios or not np.isfinite(ratios).all():
        return "no usable risk forecast"
    if not 0.4 < float(np.median(ratios)) < 2.5:
        return "risk forecast far from what the markets did"
    return None


def learn(kind: MarketType, panel: dict[str, Any]) -> dict[str, Any]:
    from core.swing_training import Study, graduate

    study = Study(panel, kind=kind)
    end = max(d.index[-1] for d in panel.values()) + (panel[kind.context].index[-1] - panel[kind.context].index[-2])
    new, result = graduate(study, end)
    if kind is FUND:
        from core.markets import FUNDS

        new["symbols"] = sorted(FUNDS)
    problem = doubts(new, load_current(kind.name), study)
    entry = {"market": kind.name, "rows": new["rows"], "data_end": new["data_end"], **result, "rejected": problem}
    if problem is None:
        path = learned_path(kind.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        joblib.dump(new, part)
        os.replace(part, path)
    _record(entry)
    return entry


def low_priority() -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # below normal: trading goes first


def main() -> int:
    low_priority()
    from core.swing_training import fetch_fund_panel, fetch_panel

    jobs = [(CRYPTO, fetch_panel)]
    if os.getenv("ALPACA_API_KEY") and os.getenv("ALPACA_API_SECRET"):
        jobs.append((FUND, fetch_fund_panel))
    failed = 0
    for kind, fetch in jobs:
        try:
            panel = fetch()
            if kind.context not in panel:
                raise RuntimeError(f"no {kind.context} prices")
            print(json.dumps(learn(kind, panel)), flush=True)
        except Exception as exc:
            failed += 1
            _record({"market": kind.name, "error": f"{type(exc).__name__}: {exc}"[:300]})
    return 1 if failed else 0


def due(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    for kind in ("crypto", "fund") if os.getenv("ALPACA_API_KEY") else ("crypto",):
        mine = [e for e in history() if e.get("market") == kind]
        good = max((e["at"] for e in mine if not e.get("error") and e.get("rules") == RULES), default=0.0)
        tried = max((e["at"] for e in mine if e.get("error") or e.get("rules") == RULES), default=0.0)
        if now - good >= EVERY_DAYS * 86400 and now - tried >= RETRY_HOURS * 3600:
            return True
    return False


def running() -> bool:
    return _child is not None and _child.poll() is None


def spawn(module: str) -> subprocess.Popen:
    """`main` of a module in a process of its own, so trading never waits for it."""
    code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from {module} import main; sys.exit(main())"
    env = {**os.environ, "OMP_NUM_THREADS": "1"}
    return subprocess.Popen(
        [sys.executable, "-s", "-E", "-c", code], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env
    )


def start() -> bool:
    global _child
    if running():
        return False
    _child = spawn("core.learning")
    return True


def stop() -> None:
    if running():
        _child.kill()
        _child.wait(10)


def tick(now: float | None = None) -> None:
    """Called by the trading loops every round. Waits five minutes after the start, then learns when it is time."""
    global _first_call
    now = time.time() if now is None else now
    _first_call = _first_call or now
    if now - _first_call >= 300 and not running() and due(now):
        start()


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
