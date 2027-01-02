# Swing engine

## The fixed mix

| Crypto (24/7, Coinbase prices) | Funds (US market hours, Alpaca prices) |
|---|---|
| BTC, ETH, SOL, BNB, XRP | SPY (S&P 500), QQQ (Nasdaq 100), IWM (smaller US companies), GLD (gold), SLV (silver) |

- **Why fixed:** letting ML confidence or trend strength pick from 26 markets did no better than random picks.
- **Setup for funds:** put free Alpaca paper keys in `.env` as `ALPACA_API_KEY` and `ALPACA_API_SECRET`.
  Without them, crypto keeps trading and `risk_warning` says what is missing.
- **Sizing:** the risk budget is split over the selected markets. The ML risk forecast sets sizes only where it
  beats plain 30-day volatility: crypto yes, funds no (tie or worse, 2018-2026). Every retrain re-checks this.
- **Hours:** funds trade only in the regular session and on prices under 20 minutes old. Orders wait overnight.
- **Confidence record:** each trade stores the ML win chance against the model's average. `swing_confidence_check`
  in `runtime_config` compares confident with less confident trades. It needs 40 finished trend trades (about
  9 months at the tested pace) and says `proven` only if chance explains the gap less than 5% of the time. It
  never changes trades. (The old `veto` switch was removed in 1.9.0: the score showed no skill.)

Backtest after costs, January 2019 to February 2026 (end of the free metal price history):

| | Return a year | Worst drop | Trades won | Months up |
|---|---|---|---|---|
| 10-market mix | +16.6% | -13.4% | 49% | 61% |

- Losing year: 2022 (-8%). The confidence record over these 397 trend trades: no better than random.
- 2025 to February 2026: +19%. Metals peaked near the end of that window and fell afterwards.
- Fund costs assumed: 0.1% per side. Gold and silver used one price a day. The coins were picked with hindsight.
- US funds like these are generally not sold to private investors in the EU; real money would need EU equivalents.

The only engine in the desktop app. The old short-term trader (`pipeline/sim_runner.py`) stays in the repository for the
web version, but is not shipped with the app and cannot be switched on there.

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
# the fixed mix of ten, then start
curl -X POST localhost:8000/sim/reset -H 'content-type: application/json' \
  -d '{"starting_capital":10000,"symbols":["BTC-USD","ETH-USD","SOL-USD","BNB-USD","XRP-USD","SPY","QQQ","IWM","GLD","SLV"],"max_pos_pct":0.02,"timeframe":"1m"}'
curl -X POST localhost:8000/sim/start

python scripts/train_swing_model.py                      # retrain crypto
python scripts/train_swing_model.py --market fund        # retrain funds (needs Alpaca keys)
python scripts/backtest_swing.py --end 2026-12-19        # walk-forward backtest
```

`/sim/reset` clears paper trades and balance. Retrain about every 90 days. Per-coin decisions are in
`/sim/state` → `runtime_config.swing_snapshot`.

## Windows app

`desktop/shell/` is the window (Electron), `desktop/app.py` the engine and local server it starts, `desktop/windows/` the
installer build. `python3 desktop/windows/build.py <work folder>` on Linux makes `MIA-Setup.exe` (needs nsis, mingw-w64,
zstd, librsvg2-bin, Node.js). Data lives in `%LOCALAPPDATA%\MIA`.

The window restarts the engine after a crash or an update. The engine ends when the window's pipe closes, so it never
stays behind on its own. Closing the window only hides it and MIA goes on trading
(setting "Keep MIA running", stored in `app.json`); the icon beside the clock opens or quits it. Window, shortcuts and taskbar pin share the ID `app.mia.desktop` and `mia.ico`.

The switch in the header chooses the account. The two run as separate processes with separate databases:

- **SIM**: paper money, all ten markets.
- **LIVE**: real money on Coinbase, crypto only. Off until the user enters a key, sets a limit and types LIVE.

## LIVE

- The key is entered in Settings (SIM) or during the LIVE setup. Saving it trades nothing.
- Keys with transfer permission are refused. Keys are encrypted for the Windows user.
- MIA uses at most the chosen limit and ignores every other coin on the account.
- Every order has a fixed ID that is saved before it is sent, so a lost answer is looked up, never sent twice.
- Limit orders end at Coinbase by themselves; the follow-up order accepts at most 1% worse than the last price.
- After losing the chosen share of the limit, MIA buys nothing until the user starts it again. It still sells.
- If coins are missing on Coinbase, or an order is refused, MIA pauses or reports it instead of guessing.
- Nothing is watched or sold while MIA is closed or the computer sleeps.

Tested with a simulated Coinbase (`tests/test_live.py`). It has not yet placed a real order.

## Live screen and automatic updates

- The window gets coin prices straight from Coinbase's public WebSocket feed. The engine's own news (trades, balance,
  settings) is pushed over `/api/stream` as soon as it is saved. Buttons wake the trading loop (`core/wake.py`).
- The screen is live; decisions still follow daily closes and the engine's regular checks.
- Releasing an update: raise `VERSION` in `desktop/server.py`, run the tests, run `python3 desktop/windows/release.py`,
  commit and push `desktop/release` to `paper-trading-hardening`. Installed copies look there every 15 minutes, check the checksum, and restart into the new version in the same window.
- A version that does not start is dropped and the previous one comes back.

## Chart and Replay pages

- **Chart** (`data/chart_data.py`): candles for MIA's markets, any US stock and any Coinbase coin. Coins move with every
  trade; stocks are asked once a second from Alpaca (IEX) while the market is open. Watching only.
- **Replay** (`desktop/replay.py`): the walk-forward `backtest` over daily prices, in its own low-priority process. It never
  touches the SIM account. Stocks ran up to December 2026 in earlier tests; gold and silver after February 2026, and the
  ten markets together, are new there.

## Self-learning (`core/learning.py`)

Part of the engine, not of the app; the app only shows `runtime/learning.json`. Five minutes after the start and then
every 30 days the trading loop starts a separate process that fits the models again and examines each learned part on the
last year, unseen by the exam model. Risk forecast: must beat plain 30-day volatility by 5%. Dip picker: must rank winners
above losers in 55% of pairs, coins only. Failed parts are off until the next exam. A model with far fewer prices or an odd forecast is rejected.
`python -m core.learning` learns at once. Replays apply the same exam at every refit.

## Five decades (index and metal history joined to fund prices, after 0.1% per side, no dividends before 2016)

| Stocks + metals, trend style | per year | worst drop | holding | its worst drop |
|---|---|---|---|---|
| 1973-1984 | +9.9% | -16% | +9.8% | -79% |
| 1985-1999 | +7.7% | -13% | +8.8% | -27% |
| 2000-2014 | +3.4% | -19% | +6.1% | -42% |
| 2015-2026 | +6.5% | -20% | +12.1% | -28% |

Developed on 1973-1999, checked once on later years, and **not** adopted because the gain did not hold up:

- learned weights for trend speeds, learned weight per market: no better than plain rules after 2000, worse for crypto;
- predicting returns (linear and trees): correlation with outcomes about zero;
- confidence score: 0.46 on 1,063 trades, where 0.50 is chance;
- four trend speeds per market: same risk-adjusted result, three times the trades;
- adding government bonds and Japan: better 1973-2014, worse since 2015 and in the mix with crypto.

What did hold up: the crypto risk forecast (passed 16 of 16 quarterly exams 2023-2026, 17-37% more accurate). "Steady" wins
more often than "trend" but earned less in every era.

## Protection (1.8.0)

- **10-trade check** (`core/reality_check.py`): at 10, 20, 30 … finished trades the last 10 and 20 are compared with the
  replay. Worse than 99% of all such runs → new purchases are half size until a later check is better. Rules never change.
- **Crypto risk limit** (`swing_crypto_risk`, 0.12): share x volatility of all coins together. Usually four coins fit at full size.
- **Loss limit in SIM**: as in LIVE, nothing new is bought after 20% of the starting money is lost, until Start is pressed.
- **Backups** (`core/backup.py`): one a day in `runtime/backups`, 14 kept, on the same disk. A damaged SIM database is replaced
  by the newest good copy at the start. LIVE is never restored by itself: an old book would not match Coinbase.

| Crypto risk limit, 2023-2026 (limit chosen on 2018-2022) | without | with |
|---|---|---|
| Ten markets, steady | +13.6%/year, drop -6.6% | +13.7%/year, drop -6.7% |
| Five coins only, steady (like LIVE) | +14.7%/year, drop -13.3% | +8.6%/year, drop -7.8% |

**Tested and left out:** selling at once in a crash (3 to 8 normal daily moves below the last close). Less return in all 20
runs, and no smaller worst drop at the wider settings: crashes often bounce before the day ends. So MIA still decides at the daily close,
and a fall of more than 50% in a day is only believed after the close.

## A cleaner brain (1.9.0)

- `pipeline/paper_runner.py` is the SIM loop. `desktop/windows/build.py` follows the imports and ships only code the app uses.
- Dip picker: stock and metal dips never reached the needed 75% win chance in 2018-2026, so that part is off. For coins it has
  to rank 55% of pairs correctly. Ten markets, steady, 2023-2026: +13.7% a year with coin dips, +13.2% without.
- When the exam rules change (`RULES` in `core/learning.py`), MIA learns again soon after the update.

## Trustworthy tests (1.10.0)

- **Loop and replay agree.** The real loop (`run_swing_cycle`) was driven day by day over July 2024 to December 2026 with equal
  fees and models: 158 trades in both, +27.5% against +27.9%, same worst drop (-6.8%), daily correlation 0.999.
- **Weekly self-check** (`core/self_check.py`): replays the time since the SIM trial began and compares every purchase.
- **Coins only**: the Replay page can leave out stocks and metals, as LIVE does.
- **Luck range** (`luck_range`): 3,000 years put together from random 40-day pieces of a replay.

| June 2018 to December 2026, after costs | per year | worst drop | one year, 5% to 95% | years that lose |
|---|---|---|---|---|
| Ten markets, steady | +12.1% | -14.7% | -5% to +33% | 13% |
| Ten markets, trend | +14.3% | -17.5% | -7% to +41% | 14% |
| Coins only, steady | +10.8% | -12.1% | -6% to +32% | 17% |
| Coins only, trend | +14.5% | -8.9% | -5% to +42% | 13% |

Checking only once a day, at the end of the day, gave about the same result (ten markets steady +12.5%). A computer that
is on every day for a while is enough for the daily decisions; one that stays off for days is not.

## Ideas for more earnings, tested and left out (December 2026)

Chosen on data up to 2022, checked on January 2023 to June 2025. July 2025 onwards was reserved for one last look at ideas that pass;
none did, so it was not used.

- **Funding rates** (Binance, all five coins): skipping or halving purchases while leveraged buyers pay 15 to 60% a year did not help
  before 2023 and changed nothing after. Skipping purchases at negative rates: lower return in both periods.
- **Interest rates** (US 10-year, stocks and metals since 1973): nine filters, none better in all four eras.
- **More markets**: nine US sector funds lowered the return in both periods; Dogecoin and Avalanche raised it before 2023 and lowered it after.
- **Holding part of the money in the S&P 500**: more return and larger drops in 1985-1999 and since 2015, less return and larger drops in
  1973-1984 and 2000-2014. A matter of taste, not an improvement.

## SIM trial and first steps to LIVE (1.10.0)

- `core/trial.py`: rules frozen by date (`RULES`). Pass: 90 days and 30 finished trades (about half a year at the usual pace), awake on 95% of
  days, no loss limit and no failed 10-trade check, fees as expected, 90% of trades as in the replay and results at most 3 points apart.
  **Raise `RULES` with every change of a trading rule**; the trial then starts again.
- LIVE may use at most 200 until the trial is passed (`FIRST_LIMIT`).
- `core/phone.py`: optional messages through ntfy.sh. The offline message is scheduled 26 hours ahead and moved every hour.
- "Keep the computer awake" is a switch in Settings, off by default.

## The core (1.11.0)

`core/core_holding.py`: 20% of the SIM account (`swing_core_share`) stays invested in the chosen funds, spread by risk (1 / volatility).
Looked at once a month with a 25% band; money goes back at once when trades need it, so trades keep their size. Key `SPY#CORE`,
strategy `SWING_CORE`; left out of win rate, 10-trade check, trial count and self-check. Coins only, and LIVE, have no core.

Ten markets, real replay engine, after costs, no interest on cash, without / with the core:

| | Steady, per year | drop | Trend, per year | drop |
|---|---|---|---|---|
| June 2018 - 2022 | +10.8% / +12.7% | -14.7% / -18.1% | +12.7% / +15.2% | -17.5% / -19.7% |
| 2023 - June 2025 | +15.0% / +20.0% | -6.7% / -7.6% | +16.4% / +20.6% | -8.5% / -8.9% |
| July 2025 - 2026 (reserved for one last look) | +11.8% / +14.8% | -6.4% / -9.1% | +15.6% / +17.6% | -6.5% / -8.7% |

An outline of the idea on stocks and metals since 1973 (20% core next to the trend rules): 11.2 to 12.9, 7.5 to 8.7, 4.1 to 4.7 and 3.9 to 5.3%
a year in four eras, with a worst drop up to 8 points larger. 30% earned still more and dropped more; 20% was fixed before the last look.
Real loop against replay, July 2024 - December 2026: the same 158 trades, +40.3% against +40.2%.

Also tested in the same round and left out: a third more risk and untrimmed coin winners (both worse in the reserved period), short positions
(worse in every era since 1985, and for coins since 2023), funding income with hedged futures (26% in 2021, 0% in 2026). Five coins were picked
knowing they had done well: with Bitcoin and Ethereum only, July 2019 - 2026 gave +7.0% a year without and +10.4% with the core (steady).
