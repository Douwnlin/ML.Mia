"""Replay: MIA's trading rules day by day over past prices, in a process of its own beside the engine.

Models are fitted again every 90 days on the days before, so no decision knows its own future. The result
goes to replay.json; the SIM account is not touched.
"""

from __future__ import annotations

import json
import os
import pickle
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

RESULT, STATUS, PRICES = Path("replay.json"), Path("replay-status.json"), Path("replay-prices.pkl")
START_MONEY = 10_000.0


def _write(file: Path, value: dict) -> None:
    part = file.with_suffix(".part")
    part.write_text(json.dumps(value))
    _patiently(lambda: part.replace(file))


def _patiently(change) -> None:
    """Windows refuses to replace or delete a file in the moment another program reads it."""
    for left in range(40, -1, -1):
        try:
            return change()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.05)


def _read(file: Path) -> dict | None:
    try:
        return json.loads(file.read_text())
    except (OSError, ValueError):
        return None


def _prices(with_funds: bool) -> dict:
    """All daily candles, fetched once a day."""
    from core.swing_training import fetch_fund_panel, fetch_panel

    today = time.strftime("%Y-%m-%d", time.gmtime())
    try:
        saved = pickle.loads(PRICES.read_bytes())  # written by this program, in the user's own folder
    except Exception:
        saved = {}
    if saved.get("day") != today:
        saved = {"day": today}
    if "crypto" not in saved:
        _write(STATUS, {"stage": "Loading coin prices"})
        saved["crypto"] = fetch_panel()
    if with_funds and "funds" not in saved:
        _write(STATUS, {"stage": "Loading stock and metal prices"})
        saved["funds"] = fetch_fund_panel()
    if not saved["crypto"]:
        raise RuntimeError("Coinbase sent no prices. Try again in a few minutes.")
    PRICES.write_bytes(pickle.dumps(saved))
    return {**saved["crypto"], **(saved.get("funds") or {} if with_funds else {})}


def work(start: str, end: str, profile: str, markets: str = "all") -> dict:
    import pandas as pd

    from core.config_runtime import default_runtime_config
    from core.markets import FUNDS
    from core.swing_training import TRAINING_FUNDS, backtest

    panel = _prices(markets == "all" and bool(os.getenv("ALPACA_API_KEY") and os.getenv("ALPACA_API_SECRET")))
    _write(STATUS, {"stage": "Trading through the past"})
    traded = [s for s in panel if s not in TRAINING_FUNDS]
    end = min(pd.Timestamp(end), max(panel[s].index[-1] for s in traded)).strftime("%Y-%m-%d")
    r = backtest(panel, start, end, {**default_runtime_config(), "swing_profile": profile}, examined=True)
    curve, hold = r["curve"], r["hold"].reindex(r["curve"].index)
    months = curve.resample("ME").last()
    months = (months / months.shift(1).fillna(1.0) - 1.0).tolist()
    names = {s: FUNDS.get(s) or {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana"}.get(s.split("-")[0], s.split("-")[0]) for s in traded}
    rows = []
    for s in traded:
        mine = [t["ret"] for t in r["trades"] if t["symbol"] == s]
        rows.append({"name": names[s], "trades": len(mine), "won": sum(x > 0 for x in mine), "average": sum(mine) / len(mine) if mine else None})
    return {
        "start": str(curve.index[0].date()),
        "end": str(curve.index[-1].date()),
        "profile": profile,
        "markets_wanted": markets,
        "luck": r["luck"],
        "invested": r["invested"],
        "funds": any(s in FUNDS for s in traded),
        "money": START_MONEY,
        "result": r["total_return"],
        "yearly": r["annual_return"] if (curve.index[-1] - curve.index[0]).days > 360 else None,
        "drop": r["max_drawdown"],
        "won": sum(t["ret"] > 0 for t in r["trades"]),
        "count": len(r["trades"]),
        "open": r["open"],
        "months_up": sum(x > 0 for x in months),
        "months": len(months),
        "hold": r["hold_return"],
        "hold_drop": r["hold_max_drawdown"],
        "curve": [[str(d.date()), round(float(v) * START_MONEY, 2), round(float(h) * START_MONEY, 2)] for d, v, h in zip(curve.index, curve, hold)],
        "markets": rows,
        "trades": [
            {"name": names[t["symbol"]], "kind": t["kind"], "opened": str(t["opened"].date()), "closed": str(t["closed"].date()), "result": t["ret"]}
            for t in r["trades"]
        ],
        "made": time.time(),
    }


def main(args: list[str]) -> int:
    """`--replay start end profile` inside MIA's data folder."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # below normal: trading goes first
    try:
        _write(RESULT, work(*args[:4]))
        _patiently(lambda: STATUS.unlink(missing_ok=True))
        return 0
    except Exception as exc:
        traceback.print_exc()
        _write(STATUS, {"error": f"The replay did not finish: {exc}"})
        return 1


class Replay:
    """Starts and watches the replay process for the window."""

    def __init__(self, command: list[str]):
        self.command, self.process, self.lock = command, None, threading.Lock()
        if "stage" in (_read(STATUS) or {}):  # left over from a program that ended halfway
            _patiently(lambda: STATUS.unlink(missing_ok=True))

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, start: str, end: str, profile: str, markets: str = "all") -> bool:
        with self.lock:
            if self.running():
                return False
            _write(STATUS, {"stage": "Starting"})
            with open("mia.log", "ab") as out:
                self.process = subprocess.Popen([*self.command, "--replay", start, end, profile, markets], stdin=subprocess.DEVNULL, stdout=out, stderr=out)
            return True

    def stop(self) -> None:
        with self.lock:
            if self.running():
                self.process.kill()
                self.process.wait(10)
                _patiently(lambda: STATUS.unlink(missing_ok=True))

    def state(self) -> dict:
        s = _read(STATUS) or {}
        return {"running": self.running(), "stage": s.get("stage") if self.running() else None, "error": s.get("error"), "result": _read(RESULT)}

    def first_run(self) -> None:
        """One replay by itself after the update, so the page is not empty."""
        if not RESULT.exists() and not STATUS.exists() and os.getenv("ALPACA_API_KEY"):
            self.start("2026-03-01", time.strftime("%Y-%m-%d"), "steady")
