# Workspace

## Overview

pnpm workspace monorepo using TypeScript. Each package manages its own dependencies.

## Stack

- **Monorepo tool**: pnpm workspaces
- **Node.js version**: 24
- **Package manager**: pnpm
- **TypeScript version**: 5.9
- **API framework**: Express 5
- **Database**: PostgreSQL + Drizzle ORM
- **Validation**: Zod (`zod/v4`), `drizzle-zod`
- **API codegen**: Orval (from OpenAPI spec)
- **Build**: esbuild (CJS bundle)

## Key Commands

- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only)
- `pnpm --filter @workspace/api-server run dev` — run API server locally

## Artifacts

### ML Trading Agent (`artifacts/trading-agent`)
- React + Vite frontend at `/`
- Dark terminal-style dashboard for algorithmic trading
- Pages: Dashboard, Chart (/:symbol), Trades, Portfolio, Config

### API Server (`artifacts/api-server`)
- Express 5 backend
- Routes: `/api/trading/*`, `/api/portfolio/*`, `/api/market/*`, `/api/system/*`, `/api/learning/*`
- ML trading engine with technical analysis (RSI, MACD, Bollinger Bands, SMA, EMA)

## System Health (debugging panel)

`GET /api/system/health` powers the **Settings → System Health** card. It runs a
dry-run check on every major subsystem and returns one entry per check.

**Maintenance rule:** whenever a new engine, loop, model, or external integration
is added to `artifacts/api-server/src/lib/*`, add a matching `checkXxx()` function
in `artifacts/api-server/src/routes/system.ts` and include it in the `Promise.all`
inside `router.get("/health", ...)`. The frontend renders the components array
dynamically — no UI change is needed.

For subsystems that don't already expose status (background loops, internal
caches), add a small heartbeat getter to the lib file (see
`getRiskMonitorHeartbeat`, `getThresholdOptimizerStatus` for the pattern).

## Database Schema (`lib/db/src/schema/trading.ts`)
- `agent_config` — strategy, risk tolerance, position sizing settings
- `trades` — trade history with PnL
- `positions` — open positions
- `portfolio_snapshots` — daily portfolio performance history

## Trading Engine (`artifacts/api-server/src/lib/trading-engine.ts`)
- Generates simulated OHLCV price data with technical indicators
- 32-symbol universe (stocks, ETFs, crypto)
- Strategies: momentum, mean_reversion, trend_following, breakout
- Signal generation based on RSI, MACD, Bollinger Bands, SMA crossovers

## Selectable Market Assets (max 5)
- `agentConfigTable.selectedSymbols` (jsonb) stores user's pick
- `GET /api/market/symbols` (watchlist) returns only selected (default 5)
- `GET /api/market/all-symbols` returns the full universe for the picker
- `PUT /api/market/selected-symbols` saves selection (max 5)
- `POST /api/market/auto-select` agent-picks top 5 by combined change% + signal confidence
- `POST /api/trading/run-all` & `POST /api/simulator/run-all` execute the agent on all selected symbols simultaneously
- Frontend: `components/symbol-picker.tsx` dialog used from Dashboard (sky accent) and Simulator (emerald accent)

See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details.
