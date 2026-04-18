from core.logger import log_event
from data.candles import load_ohlcv
from state.market_state import MarketStateEngine
from state.scenario_labels import apply_scenario_labels
from ml.scenario_model import train_scenario_model, load_model

_MIN_ROWS = 50


def _prepare_df(symbol: str, timeframe: str):
    df = load_ohlcv(symbol, timeframe)
    if df is None or getattr(df, "empty", True) or len(df) < _MIN_ROWS:
        return None
    df = MarketStateEngine().compute(df)
    df = apply_scenario_labels(df)
    if df is None or getattr(df, "empty", True) or len(df) < _MIN_ROWS:
        return None
    return df


def walk_forward_retrain(symbol="BTC/USD", timeframe="15m", retrain_days=7, trades=None):
    """
    Load scenario model from disk if present. Train once if missing and data is available.
    Full periodic retraining should be scheduled externally (e.g. weekly job), not on every bot tick.
    """
    del retrain_days, trades  # reserved for future scheduled retrain API

    try:
        return load_model()
    except Exception:
        pass

    log_event("No scenario model on disk; training new one from OHLCV...", "INFO")
    df = _prepare_df(symbol, timeframe)
    if df is None:
        log_event(
            "walk_forward_retrain: insufficient candle data; skip training until feed is available.",
            "WARNING",
        )
        return None

    model = train_scenario_model(df)
    log_event("Scenario model trained and saved.", "INFO")
    return model
