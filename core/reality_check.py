"""
After every 10 finished trades: are MIA's real results still within what the replay calls normal?

Ten trades say little about skill, so this never changes the rules or learns from luck. It only halves new
purchases while the last 10 or 20 trades are worse than 99% of all such runs in the replay of 2018-2026.
A MIA that works as designed trips it by bad luck in about 1 of 25 (ten markets) to 1 of 10 (coins only) stretches of
30 trades; one that loses 5% more per trade than it should is caught within 30 trades about half to three
quarters of the time.
"""

from __future__ import annotations

from typing import Any

EVERY = 10
# (coins only?, profile) -> {trades: lowest normal average result per trade}, walk-forward replay after costs
NORMAL = {
    (False, "steady"): {10: -0.055, 20: -0.045},
    (False, "trend"): {10: -0.082, 20: -0.063},
    (True, "steady"): {10: -0.098, 20: -0.067},
    (True, "trend"): {10: -0.094, 20: -0.048},
}


def reality_check(returns: list[float], profile: str, coins_only: bool) -> dict[str, Any]:
    """`returns`: result of every finished position, newest first, as a fraction of the money put in."""
    seen = len(returns) // EVERY * EVERY  # judged at 10, 20, 30 … trades and not in between
    out: dict[str, Any] = {"trades": len(returns), "checked": seen, "status": "collecting", "average": None, "limit": None}
    if not seen:
        return out
    judged = returns[len(returns) - seen :]
    out["status"] = "normal"
    for n, limit in NORMAL[(coins_only, "trend" if profile == "trend" else "steady")].items():
        if seen >= n:
            average = sum(judged[:n]) / n
            if out["average"] is None or average < limit:
                out.update(average=round(average, 4), limit=limit)
            if average < limit:
                out["status"] = "below"
    return out
