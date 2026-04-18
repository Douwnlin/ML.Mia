# Mia UI Component Contracts

The new web and mobile apps should implement these reusable components with equivalent props.

## MetricCard
- `label: string`
- `value: string`
- `delta?: string`
- `tone?: "neutral" | "profit" | "loss" | "warning"`

## EquityChartPanel
- `points: { ts: string; value: number }[]`
- `height?: number`
- `showDrawdown?: boolean`

## BrainStatusPanel
- `mode: string`
- `marketScore: number`
- `sentiment: string`
- `drawdownMode: string`
- `maxExposure: number`

## TradeTable
- `rows: { timestamp: string; symbol: string; side: string; strategy?: string; pnl: number; fees?: number }[]`
- `maxRows?: number`

## RiskControlPanel
- `running: boolean`
- `symbols: string[]`
- `timeframe: string`
- `startingCapital: number`
- `maxPosPct: number`

## OrdersTimeline
- `rows: { id?: string; timestamp?: string; symbol?: string; side?: string; status?: string; retries?: number }[]`
