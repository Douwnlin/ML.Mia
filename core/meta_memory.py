from core.persistence import insert_meta_trade, load_meta_trades


def log_trade(symbol: str, scenario: str, strategy: str, pnl: float) -> None:
    insert_meta_trade(symbol=symbol, scenario=scenario, strategy=strategy, pnl=pnl)


def load_memory(symbol: str | None = None, scenario: str | None = None, limit: int = 2000) -> list[dict]:
    return load_meta_trades(symbol=symbol, scenario=scenario, limit=limit)
