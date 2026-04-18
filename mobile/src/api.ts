import axios from "axios";

export type SimState = {
  running: boolean;
  symbols: string[];
  timeframe: string;
  starting_capital: number;
  equity: number;
  drawdown_mode: string;
  brain_mode: string;
  brain_score: number;
  market_sentiment: string;
  max_pos_pct: number;
};

export type SimTrade = {
  timestamp: string;
  symbol: string;
  side: string;
  strategy?: string | null;
  pnl: number;
};

export type Metrics = {
  total_pnl: number;
  win_rate: number;
  sharpe: number;
  max_drawdown: number;
  trades: number;
};

export type Candle = {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

const API_BASE = process.env.EXPO_PUBLIC_API_BASE_URL || "http://localhost:8000";

const client = axios.create({
  baseURL: API_BASE,
  timeout: 10000
});

async function request<T>(path: string, method: "GET" | "POST" = "GET"): Promise<T> {
  const res = await client.request<T>({
    url: path,
    method
  });
  return res.data;
}

export const api = {
  getState: () => request<SimState>("/sim/state"),
  getTrades: (limit = 100) => request<SimTrade[]>(`/sim/trades?limit=${limit}`),
  getMetrics: () => request<Metrics>("/metrics?days=30"),
  getCandles: (symbol = "BTC-USD", timeframe = "15m", limit = 60) =>
    request<Candle[]>(`/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}&limit=${limit}`),
  start: () => request("/trade/start", "POST"),
  stop: () => request("/trade/stop", "POST")
};
