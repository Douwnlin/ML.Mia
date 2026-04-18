export type MetricTone = "neutral" | "profit" | "loss" | "warning";

export type MetricCardProps = {
  label: string;
  value: string;
  delta?: string;
  tone?: MetricTone;
};

export type EquityPoint = {
  ts: string;
  value: number;
};

export type EquityChartPanelProps = {
  points: EquityPoint[];
  height?: number;
  showDrawdown?: boolean;
};

export type BrainStatusPanelProps = {
  mode: string;
  marketScore: number;
  sentiment: string;
  drawdownMode: string;
  maxExposure: number;
};

export type TradeRow = {
  timestamp: string;
  symbol: string;
  side: string;
  strategy?: string;
  pnl: number;
  fees?: number;
};

export type TradeTableProps = {
  rows: TradeRow[];
  maxRows?: number;
};

export type RiskControlPanelProps = {
  running: boolean;
  symbols: string[];
  timeframe: string;
  startingCapital: number;
  maxPosPct: number;
};

export type OrderRow = {
  id?: string;
  timestamp?: string;
  symbol?: string;
  side?: string;
  status?: string;
  retries?: number;
};

export type OrdersTimelineProps = {
  rows: OrderRow[];
};
