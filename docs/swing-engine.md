# Swing engine (paper trading)

Default engine in SIM mode. LIVE and SANDBOX do not use it. Set `swing_enabled: false` in the
runtime config to go back to the short-term scalper.

## Profiles

| `swing_profile` | What it does |
|---|---|
| `steady` (default) | Trend trades, half sold at a profit target, plus one ML-picked dip trade at a time |
| `trend` | Trend trades only: fewer wins, larger ones |

## How it decides

| Step | What | Where |
|---|---|---|
| Trend entry / exit | Enter above the 20, 50 and 100-day averages; leave when at most one still holds | `core/swing_engine.py` |
| Profit target | Sell half of a trend position after a rise of 0.75 × the forecast 20-day move | `profit_target` |
| Dip entry | Sharp pullback in an uptrend, only if the ML win chance is at least 75% | `core/ml/dip_model.py` |
| Dip exit | Back above the 10-day average, after 10 days, or when the uptrend breaks | `dip_exit` |
| Size | ML forecasts volatility for the next 10 days; wilder coin → smaller position | `core/ml/risk_model.py` |
| Orders | Rest a limit order for 6 hours (0.25% fee), then go to market (0.5% + slippage) | `pipeline/swing_runner.py` |
| Direction score | ML trend win probability, recorded only | `core/ml/edge_model.py` |

Decisions use finished daily candles. Win rate in `swing_stats` counts finished positions, never partial sales.

## Results after costs

Settings were chosen on 2019–2024 for BTC, ETH, SOL, BNB and XRP, then frozen. "Before" is the trend-only
version with market orders.

| Data | Win rate before → steady | Return a year | Worst drop |
|---|---|---|---|
| Design years 2019–2024 | 32% → 56% | 28% → 27% | -26% → -17% |
| 2025–2026, same coins (looked at twice) | 30% → 47% | 5.6% → 4.6% | -13% → -9% |
| 6 unseen coins, 2020–2026 | 29% → 49% | 16% → 17% | -27% → -22% |
| 6 unseen coins, 2025–2026 only | 22% → 41% | -6.6% → -5.0% | -21% → -15% |
| Bitcoin 2013–2018 | 44% → 60% | 36% → 27% | -19% → -19% |

`run_sim_loop` itself, replayed hour by hour over 2025–2026 with a restart and random exchange timeouts:
+8.4% total, 50% of 56 positions won, worst drop -11%.

(Unseen coins: ADA, AVAX, DOGE, DOT, LINK, LTC. They are not covered by the shipped model.)

Known limits:

- The dip model ranked trades well in 2020–2024 (0.61) but not in 2025–2026 (0.52, where 0.50 is a coin
  flip). Plain dip rules without ML did about as well overall.
- ML could not predict trend direction (0.47–0.52).
- Chasing a higher win rate costs money: selling all at the target won 63% of design-year trades but cut the
  yearly return from 28% to 17%.
- Losing months stay common: about 4 in 10 months were positive in 2025–2026. 2022 lost about 11%.
- Coins were picked knowing they survived until 2026. Prices came from Bitstamp and Binance, not Coinbase.
- Limit-order fills assume price must trade 0.05% beyond the order (about 96% filled within 6 hours).

## Safety

- A trade, its balance change and its records are saved together or not at all (`swing_book` table).
- Settings, Stop, deposits and the trading loop only write their own fields, so they cannot undo each other.
- `/sim/reset` during a cycle wins; the running cycle is dropped.
- A price more than 50% from the last daily close is treated as a bad feed and ignored.
- Repeated failures slow the loop down (up to 5 minutes) and send one alert.
- Dip trades pause for 90 days if the last 8 lost money overall.
- Models older than 180 days raise a warning in `risk_warning`.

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
