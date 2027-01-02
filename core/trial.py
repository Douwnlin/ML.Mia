"""
The SIM trial: frozen rules, a fixed goal set beforehand, and every condition checked from what MIA stored.

It shows that MIA works as designed. Some months are far too short to prove that she makes money.
Changing the rules, the trading style or the markets starts a new trial.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

RULES = "2027-01-02"  # change this date with every change of a trading rule: the trial then starts again
DAYS, TRADES, AWAKE, AGREE, APART = 90, 30, 0.95, 0.90, 0.03
FEES = {"crypto": 0.0035, "fund": 0.00105}  # share of each purchase and sale that may go to fees
FILE = Path("runtime") / "trial.json"  # the LIVE account reads the verdict here


def follow(old: dict[str, Any] | None, profile: str, symbols: list[str], nav: float, now: float | None = None) -> dict[str, Any]:
    """The trial record after one more check of the markets."""
    now = time.time() if now is None else now
    day, same = time.strftime("%Y-%m-%d", time.gmtime(now)), {"rules": RULES, "profile": profile, "markets": sorted(symbols)}
    if not old or any(old.get(k) != v for k, v in same.items()):
        return {**same, "started": now, "nav": nav, "last": now, "day": day, "days_awake": 1, "longest_gap": 0.0, "problems": []}
    t = {**old, "last": now, "longest_gap": max(float(old["longest_gap"]), (now - float(old["last"])) / 3600.0)}
    if day != old["day"]:
        t.update(day=day, days_awake=int(old["days_awake"]) + 1)
    return t


def note(trial: dict[str, Any], problem: str) -> None:
    if problem not in trial["problems"]:
        trial["problems"] = [*trial["problems"], problem]


def finished(trades: list[dict], since: float) -> list[dict]:
    """Trades opened and completely sold during the trial. The core holding is not a trade."""
    out = []
    for t in trades:
        if t.get("strategy") == "SWING_CORE":
            continue
        try:
            f = json.loads(t.get("features_json") or "{}")
        except (TypeError, ValueError):
            continue
        if f.get("full_position_close") and _unix(t["timestamp"]) >= since:
            out.append(t)
    return out


def _unix(text: str) -> float:
    from datetime import datetime, timezone

    d = datetime.fromisoformat(str(text))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def fee_shares(trades: list[dict], since: float) -> dict[str, float]:
    """Fees as a share of everything bought and sold, by kind of market."""
    from core.markets import is_fund

    paid, moved = {"crypto": 0.0, "fund": 0.0}, {"crypto": 0.0, "fund": 0.0}
    for t in trades:
        if _unix(t["timestamp"]) < since:
            continue
        bought = float((json.loads(t.get("features_json") or "{}")).get("closed_notional_usd") or 0.0)
        kind = "fund" if is_fund(t["symbol"]) else "crypto"
        paid[kind] += float(t.get("fees") or 0.0)
        moved[kind] += 2.0 * bought + float(t.get("gross_pnl") or 0.0)
    return {k: paid[k] / moved[k] for k in paid if moved[k] > 0}


def verdict(trial: dict[str, Any], trades: list[dict], check: dict[str, Any] | None, now: float | None = None) -> dict[str, Any]:
    """Every condition with its state: True, False, or None while it is too early to say."""
    now = time.time() if now is None else now
    since = float(trial["started"])
    days, done = int((now - since) // 86400), len(finished(trades, since))
    awake = trial["days_awake"] / max(1, days + 1)
    fees = fee_shares(trades, since)
    agree = (check or {}).get("agree") if (check or {}).get("trial") == since else None
    apart = (check or {}).get("apart") if agree is not None else None
    rows = [
        ("days", f"{min(days, DAYS)} of {DAYS} days", True if days >= DAYS else None),
        ("trades", f"{min(done, TRADES)} of {TRADES} finished trades", True if done >= TRADES else None),
        ("awake", f"Awake on {min(1.0, awake):.0%} of days (needs {AWAKE:.0%})", None if days < 7 else awake >= AWAKE),
        ("safety", "; ".join(trial["problems"]) or "No safety problems", not trial["problems"]),
        ("fees", "Fees as expected" if fees else "Fees: no trades yet", all(v <= FEES[k] for k, v in fees.items()) if fees else None),
        (
            "replay",
            "Compared with the replay: too few trades yet"
            if agree is None
            else f"{agree:.0%} of trades match the replay (needs {AGREE:.0%}), results {abs(apart or 0.0):.1%} apart",
            None if agree is None else agree >= AGREE and abs(apart or 0.0) <= APART,
        ),
    ]
    checks = [{"name": n, "text": t, "ok": ok} for n, t, ok in rows]
    full = days >= DAYS and done >= TRADES
    status = "passed" if full and all(c["ok"] for c in checks) else "failed" if full or trial["problems"] else "running"
    return {"status": status, "started": since, "rules": trial["rules"], "checks": checks, "longest_gap": round(trial["longest_gap"], 1)}


def save(result: dict[str, Any]) -> None:
    try:
        part = FILE.with_suffix(".part")
        part.write_text(json.dumps(result))
        part.replace(FILE)
    except OSError:
        pass  # Windows refuses while another program reads it; the next round writes it


def passed(folder: Path = Path(".")) -> bool:
    try:
        r = json.loads((folder / FILE).read_text())
        return r["status"] == "passed" and r["rules"] == RULES
    except (OSError, ValueError, KeyError):
        return False
