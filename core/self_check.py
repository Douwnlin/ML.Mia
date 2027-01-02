"""
Once a week: would the replay have made the same trades as SIM did since the trial began?

A difference means that MIA slept through a trade, prices differed, or something is broken. Runs in a process
of its own and only reads the account.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

FILE = Path("runtime") / "self-check.json"
EVERY, RETRY, NEAR = 7 * 86400, 86400, 3  # NEAR: days between two purchases that still count as the same trade
MIN_TRADES = 3
_child: Any = None


def latest() -> dict[str, Any] | None:
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return None


def compare(sim: list[tuple], replay: list[tuple]) -> dict[str, Any]:
    """Both lists hold (symbol, kind, day bought as a pandas Timestamp). Each trade is matched once."""
    left, both = list(replay), 0
    only_sim = []
    for s in sorted(sim, key=lambda x: x[2]):
        near = [r for r in left if r[:2] == s[:2] and abs((r[2] - s[2]).days) <= NEAR]
        if near:
            left.remove(min(near, key=lambda r: abs((r[2] - s[2]).days)))
            both += 1
        else:
            only_sim.append(s)
    total = both + len(only_sim) + len(left)
    say = lambda x: f"{x[0]} {x[1]} {x[2].date()}"  # noqa: E731
    return {
        "both": both,
        "only_sim": [say(x) for x in only_sim],
        "only_replay": [say(x) for x in left],
        "agree": both / total if total >= MIN_TRADES else None,
    }


def account_trades(trades: list[dict], positions: dict[str, dict], since: float) -> list[tuple]:
    import pandas as pd

    from core.trial import _unix, finished

    rows = [(t["symbol"], t["strategy"], t["timestamp"]) for t in finished(trades, since)]
    rows += [(p["symbol"], p["strategy"], p["timestamp"]) for p in positions.values() if p["strategy"] != "SWING_CORE" and _unix(p["timestamp"]) >= since]
    day = lambda x: pd.Timestamp(_unix(x), unit="s").normalize()  # noqa: E731
    return [(s, "dip" if "DIP" in k else "trend", day(at)) for s, k, at in rows]


def check(panel: dict[str, Any], state: dict[str, Any], trades: list[dict], positions: dict[str, dict]) -> dict[str, Any]:
    import pandas as pd

    from core.swing_training import TRAINING_FUNDS, backtest

    rc = state["runtime_config"]
    trial = rc["trial"]
    panel = {s: d for s, d in panel.items() if s in trial["markets"] or s in TRAINING_FUNDS}
    first = pd.Timestamp(trial["started"], unit="s").normalize() - pd.Timedelta(days=1)  # the day MIA decided on first
    end = min(d.index[-1] for s, d in panel.items() if s not in TRAINING_FUNDS)
    r = backtest(panel, str(first.date()), str(end.date()), rc, examined=True)
    theirs = [(t["symbol"], t["kind"], t["opened"]) for t in r["trades"]] + r["open_positions"]
    # Purchases after the last common day are too new to compare.
    mine = [x for x in account_trades(trades, positions, float(trial["started"])) if x[2] <= end]
    out = compare(mine, theirs)
    nav = float(rc.get("swing_nav") or trial["nav"]) + float(rc.get("cumulative_withdrawals") or 0.0)
    out["apart"] = nav / float(trial["nav"]) - 1.0 - r["total_return"]
    return {**out, "trial": trial["started"], "until": str(end.date()), "replay_return": r["total_return"]}


def main() -> int:
    from core.learning import low_priority
    from core.persistence import load_sim_state, load_sim_trades, load_swing_book
    from core.swing_training import fetch_fund_panel, fetch_panel

    low_priority()
    try:
        funds = fetch_fund_panel() if os.getenv("ALPACA_API_KEY") and os.getenv("ALPACA_API_SECRET") else {}
        out = check({**fetch_panel(), **funds}, load_sim_state(), load_sim_trades(5000), load_swing_book()["positions"])
        code = 0
    except Exception as exc:
        out, code = {"error": f"{type(exc).__name__}: {exc}"[:300]}, 1
    old = latest() or {}
    FILE.parent.mkdir(exist_ok=True)
    keep = {k: old[k] for k in old if k not in ("error", "at")} if code else {}
    FILE.write_text(json.dumps({**keep, **out, "at": time.time()}))
    return code


def due(trial: dict[str, Any], now: float) -> bool:
    last = latest() or {}
    if last.get("error"):
        return now - float(last["at"]) >= RETRY
    return now - max(float(trial["started"]), float(last.get("at") or 0.0)) >= EVERY


def tick(trial: dict[str, Any], now: float | None = None) -> None:
    global _child
    from core import learning

    now = time.time() if now is None else now
    if not learning.running() and (_child is None or _child.poll() is not None) and due(trial, now):
        _child = learning.spawn("core.self_check")


def stop() -> None:
    if _child is not None and _child.poll() is None:
        _child.kill()
        _child.wait(10)


if __name__ == "__main__":
    sys.exit(main())
