from core.logger import log_event
from data.candles import load_ohlcv
from state.market_state import MarketStateEngine
from state.scenario_labels import apply_scenario_labels
from ml.scenario_model import train_scenario_model, load_model
from risk.controls import RiskManager
from strategies.strategy_selector import StrategySelector

# --- Load data ---
df = load_ohlcv()

# --- Market state ---
state_engine = MarketStateEngine()
df = state_engine.compute(df)

# --- Label regimes ---
df = apply_scenario_labels(df)

# --- Train or load model ---
try:
    model = load_model()
except:
    model = train_scenario_model(df)

# --- Predict current scenario ---
latest = df.iloc[-1]
scenario = model.predict([[latest["volatility"], latest["trend_strength"]]])[0]
log_event(f"Current Scenario: {scenario}", "INFO")

# --- Risk ---
risk = RiskManager()
if risk.can_trade():
    log_event("Paper trade allowed", "INFO")

selector = StrategySelector()
signal = selector.select(scenario, df)

if signal and signal.side:
    log_event(
        f"Signal: {signal.side} | Confidence: {signal.confidence:.2f}",
        "INFO",
    )
else:
    log_event("No trade", "INFO")
