export type SimState = {
  running: boolean;
  symbol: string;
  symbols: string[];
  timeframe: string;
  starting_capital: number;
  equity: number;
  peak_equity: number;
  drawdown: number;
  drawdown_mode: string;
  max_pos_pct: number;
  current_exposure: number;
  brain_score: number;
  brain_mode: string;
  brain_max_exposure: number;
  brain_max_positions: number;
  market_sentiment: string;
  news_risk_score: number;
  news_positive_score: number;
  updated_at?: string | null;
};

export type SimTrade = {
  timestamp: string;
  symbol: string;
  scenario?: string | null;
  strategy?: string | null;
  side: string;
  entry: number;
  exit: number;
  gross_pnl: number;
  fees: number;
  pnl: number;
};

export type Order = {
  id?: string | null;
  symbol?: string | null;
  side?: string | null;
  status?: string | null;
  retries: number;
  filled_price?: number | null;
  timestamp?: string | null;
};

export type Metrics = {
  total_pnl: number;
  win_rate: number;
  sharpe: number;
  max_drawdown: number;
  trades: number;
};

export type WsSnapshot = {
  type: string;
  generated_at: string;
  state: SimState;
  trades: SimTrade[];
  orders: Order[];
};
