class PnLManager:
    def __init__(self):
        # List of dicts containing all trades
        self.trades = []

    def update_pnl(self, df):
        """
        Update PnL for each open trade using latest close price.
        Assumes self.trades contains trade dicts with:
        'side', 'size', 'entry_price', 'pnl'
        """
        latest_price = df["close"].iloc[-1]
        for trade in self.trades:
            if trade["side"] == "long":
                trade["pnl"] = (latest_price - trade["entry_price"]) * trade["size"]
            elif trade["side"] == "short":
                trade["pnl"] = (trade["entry_price"] - latest_price) * trade["size"]
        return self.trades
