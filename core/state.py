from collections import defaultdict
from core.config import BotConfig
from core.persistence import init_db, load_trades, load_equity

init_db()

trades = load_trades()

performance = {
    "equity": load_equity(),
    "pnl_by_regime": {},
}

current_regime = "UNKNOWN"
bot_running = True
kill_switch_triggered = False
position = None  # or dict when open
starting_capital = 10_000
equity = starting_capital
candles = None
config = BotConfig()
portfolio = {
    "BTC-USD": {"equity": 5000},
    "ETH-USD": {"equity": 5000}
}

