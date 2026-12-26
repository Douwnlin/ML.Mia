# Swing engine (paper trading)

Default engine in SIM mode. LIVE and SANDBOX do not use it. Set `swing_enabled: false` in the
runtime config to go back to the short-term scalper.

## How it decides

| Step | What | Where |
|---|---|---|
| Direction | Enter when price is above its 20, 50 and 100-day averages; leave when at most one still holds | `core/swing_engine.py` |
| Size | ML forecasts volatility for the next 10 days; wilder coin → smaller position | `core/ml/risk_model.py` |
| Risk trim | Sell down when a position is 25% above its target size | `pipeline/swing_runner.py` |
| Direction score | ML win probability, recorded only (`swing_edge_gate: "veto"` lets it block entries) | `core/ml/edge_model.py` |

Decisions use finished daily candles. Paper fills charge 0.5% per side plus slippage (`exec_fee_rate`).

## Results after costs

Every design choice used 2019–2024. 2025–2026 was tested once, with models retrained on the past only.

| | MIA swing | Buy and hold (same 5 coins) |
|---|---|---|
| 2019–2024 return per year | +28% | +87% |
| 2019–2024 worst drop | -26% | -72% |
| 2025-01 to 2026-12 total | +11% | -55% |
| 2025-01 to 2026-12 worst drop | -13% | -70% |

- Replaying `run_sim_loop` itself over 2025–2026, with a restart and random exchange timeouts: +11.2%.
- 30% of trades win, and 7 of 24 test months were positive. Profit comes from a few large trends.
- Resampling the test period gives roughly -11% to +28% a year (90% range). Losing years are likely.
- 2022 lost 15%.
- The volatility forecast beat plain 30-day volatility on all 5 coins, but simple sizing earned slightly
  more in the test (+15%). Its proven benefit is accuracy, not profit.
- ML could not predict direction: ranking score 0.47–0.52 (0.50 is a coin flip).
- The coins were picked knowing they survived until 2026, which flatters every figure above.
- Prices came from Bitstamp (BTC) and Binance (others), not Coinbase.

## Use

```bash
# five covered coins, then start
curl -X POST localhost:8000/sim/reset -H 'content-type: application/json' \
  -d '{"starting_capital":10000,"symbols":["BTC-USD","ETH-USD","SOL-USD","BNB-USD","XRP-USD"],"max_pos_pct":0.02,"timeframe":"1m"}'
curl -X POST localhost:8000/sim/start

python scripts/train_swing_model.py                      # retrain; keeps the old model if not better than baseline
python scripts/backtest_swing.py --end 2026-12-19        # walk-forward backtest
```

`/sim/reset` clears paper trades and balance. Retrain about every 90 days. Per-coin decisions are in
`/sim/state` → `runtime_config.swing_snapshot`.
