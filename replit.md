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
- Routes: `/api/trading/*`, `/api/portfolio/*`, `/api/market/*`
- ML trading engine with technical analysis (RSI, MACD, Bollinger Bands, SMA, EMA)

## Database Schema (`lib/db/src/schema/trading.ts`)
- `agent_config` — strategy, risk tolerance, position sizing settings
- `trades` — trade history with PnL
- `positions` — open positions
- `portfolio_snapshots` — daily portfolio performance history

## Trading Engine (`artifacts/api-server/src/lib/trading-engine.ts`)
- Generates simulated OHLCV price data with technical indicators
- Strategies: momentum, mean_reversion, trend_following, breakout
- Signal generation based on RSI, MACD, Bollinger Bands, SMA crossovers

See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details.
