# core/config.py

MAX_ASSETS = 5

DEFAULT_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AAPL",
    "TSLA",
]

class BotConfig:
    def __init__(self):
        self.symbol = "BTC-USD"

        # Strategy toggles
        self.trend_enabled = True
        self.mr_enabled = True

        # Risk controls
        self.max_position_pct = 0.02
        self.max_daily_drawdown = 0.05

        # Execution
        self.slippage = 0.0005
        self.fee = 0.0006
        self.live_trading = False