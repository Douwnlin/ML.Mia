from datetime import date

from core import state
from core.runtime_health import traced

daily_pnl = {}
kill_switch = False

def update_daily_pnl(pnl):
    today = str(date.today())
    daily_pnl[today] = daily_pnl.get(today, 0) + pnl

    if daily_pnl[today] < -state.config.max_daily_drawdown * state.equity:
        trigger_kill_switch()

def trigger_kill_switch():
    global kill_switch
    kill_switch = True
    state.bot_running = False


@traced("risk.can_open_position")
def can_open_position(equity, positions, max_total_exposure=0.10):
    total = sum(p["size_usd"] for p in positions.values()) if positions else 0
    return total < equity * max_total_exposure


def position_size(equity, base_pct, confidence):
    # confidence = 0 -> 1
    multiplier = 0.5 + max(0.0, min(1.0, float(confidence)))  # 0.5 -> 1.5
    return equity * base_pct * multiplier
