export interface PriceCandle {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  sma20?: number | null;
  sma50?: number | null;
  ema12?: number | null;
  ema26?: number | null;
  rsi?: number | null;
  macd?: number | null;
  macdSignal?: number | null;
  bollingerUpper?: number | null;
  bollingerLower?: number | null;
}

export interface TechnicalIndicators {
  rsi: number | null;
  macd: number | null;
  macdSignal: number | null;
  macdHistogram: number | null;
  sma20: number | null;
  sma50: number | null;
  ema12: number | null;
  ema26: number | null;
  bollingerUpper: number | null;
  bollingerMiddle: number | null;
  bollingerLower: number | null;
  atr: number | null;
  volume: number | null;
  volumeSma: number | null;
}

export type Signal = "BUY" | "SELL" | "HOLD";

const SYMBOLS: Record<string, { name: string; basePrice: number; volatility: number }> = {
  AAPL: { name: "Apple Inc.", basePrice: 185, volatility: 0.015 },
  TSLA: { name: "Tesla Inc.", basePrice: 248, volatility: 0.035 },
  NVDA: { name: "NVIDIA Corp.", basePrice: 875, volatility: 0.028 },
  MSFT: { name: "Microsoft Corp.", basePrice: 420, volatility: 0.012 },
  AMZN: { name: "Amazon.com Inc.", basePrice: 185, volatility: 0.018 },
  GOOGL: { name: "Alphabet Inc.", basePrice: 168, volatility: 0.016 },
  META: { name: "Meta Platforms", basePrice: 502, volatility: 0.022 },
  SPY: { name: "S&P 500 ETF", basePrice: 520, volatility: 0.01 },
  NFLX: { name: "Netflix Inc.", basePrice: 612, volatility: 0.024 },
  AMD: { name: "Advanced Micro Devices", basePrice: 168, volatility: 0.032 },
  INTC: { name: "Intel Corp.", basePrice: 38, volatility: 0.025 },
  COIN: { name: "Coinbase Global", basePrice: 218, volatility: 0.045 },
  PLTR: { name: "Palantir Technologies", basePrice: 28, volatility: 0.04 },
  SHOP: { name: "Shopify Inc.", basePrice: 78, volatility: 0.03 },
  UBER: { name: "Uber Technologies", basePrice: 72, volatility: 0.026 },
  DIS: { name: "Walt Disney Co.", basePrice: 110, volatility: 0.018 },
  JPM: { name: "JPMorgan Chase", basePrice: 198, volatility: 0.014 },
  V: { name: "Visa Inc.", basePrice: 275, volatility: 0.012 },
  MA: { name: "Mastercard Inc.", basePrice: 458, volatility: 0.013 },
  WMT: { name: "Walmart Inc.", basePrice: 62, volatility: 0.011 },
  KO: { name: "Coca-Cola Co.", basePrice: 62, volatility: 0.009 },
  PEP: { name: "PepsiCo Inc.", basePrice: 172, volatility: 0.01 },
  NKE: { name: "Nike Inc.", basePrice: 92, volatility: 0.017 },
  BA: { name: "Boeing Co.", basePrice: 175, volatility: 0.028 },
  XOM: { name: "Exxon Mobil", basePrice: 118, volatility: 0.018 },
  CVX: { name: "Chevron Corp.", basePrice: 158, volatility: 0.017 },
  QQQ: { name: "Invesco QQQ Trust", basePrice: 460, volatility: 0.013 },
  VOO: { name: "Vanguard S&P 500", basePrice: 478, volatility: 0.011 },
  GLD: { name: "SPDR Gold Trust", basePrice: 218, volatility: 0.012 },
  BTC: { name: "Bitcoin", basePrice: 67500, volatility: 0.04 },
  ETH: { name: "Ethereum", basePrice: 3450, volatility: 0.045 },
  SOL: { name: "Solana", basePrice: 168, volatility: 0.06 },
};

function seededRandom(seed: number): number {
  const x = Math.sin(seed) * 10000;
  return x - Math.floor(x);
}

function generatePriceSeries(symbol: string, days: number): number[] {
  const info = SYMBOLS[symbol] || { basePrice: 100, volatility: 0.02 };
  const prices: number[] = [info.basePrice];
  const seedBase = symbol.split("").reduce((a, c) => a + c.charCodeAt(0), 0);
  // Slide the random walk forward each minute so indicators evolve over time
  const timeShift = Math.floor(Date.now() / 60_000);

  for (let i = 1; i < days; i++) {
    const rand = seededRandom(seedBase + (i + timeShift) * 37) * 2 - 1;
    const trend = 0.0003;
    const change = prices[i - 1] * (trend + info.volatility * rand);
    prices.push(Math.max(prices[i - 1] + change, 1));
  }
  return prices;
}

function calculateSMA(prices: number[], period: number): (number | null)[] {
  return prices.map((_, i) => {
    if (i < period - 1) return null;
    const slice = prices.slice(i - period + 1, i + 1);
    return slice.reduce((a, b) => a + b, 0) / period;
  });
}

function calculateEMA(prices: number[], period: number): (number | null)[] {
  const k = 2 / (period + 1);
  const ema: (number | null)[] = new Array(period - 1).fill(null);
  let prev = prices.slice(0, period).reduce((a, b) => a + b, 0) / period;
  ema.push(prev);
  for (let i = period; i < prices.length; i++) {
    prev = prices[i] * k + prev * (1 - k);
    ema.push(prev);
  }
  return ema;
}

function calculateRSI(prices: number[], period = 14): (number | null)[] {
  const rsi: (number | null)[] = [];
  for (let i = 0; i < prices.length; i++) {
    if (i < period) { rsi.push(null); continue; }
    const changes = prices.slice(i - period, i + 1).map((p, j, arr) => j === 0 ? 0 : p - arr[j - 1]).slice(1);
    const gains = changes.filter(c => c > 0);
    const losses = changes.filter(c => c < 0).map(c => Math.abs(c));
    const avgGain = gains.reduce((a, b) => a + b, 0) / period;
    const avgLoss = losses.reduce((a, b) => a + b, 0) / period;
    if (avgLoss === 0) { rsi.push(100); continue; }
    const rs = avgGain / avgLoss;
    rsi.push(100 - 100 / (1 + rs));
  }
  return rsi;
}

function calculateBollinger(prices: number[], period = 20, stdDev = 2): { upper: (number | null)[]; lower: (number | null)[] } {
  const sma = calculateSMA(prices, period);
  const upper: (number | null)[] = [];
  const lower: (number | null)[] = [];
  for (let i = 0; i < prices.length; i++) {
    if (sma[i] === null) { upper.push(null); lower.push(null); continue; }
    const slice = prices.slice(i - period + 1, i + 1);
    const mean = sma[i] as number;
    const std = Math.sqrt(slice.reduce((a, p) => a + Math.pow(p - mean, 2), 0) / period);
    upper.push(mean + stdDev * std);
    lower.push(mean - stdDev * std);
  }
  return { upper, lower };
}

function calculateATR(highs: number[], lows: number[], closes: number[], period = 14): (number | null)[] {
  const trs = closes.map((c, i) => {
    if (i === 0) return highs[i] - lows[i];
    const prevClose = closes[i - 1];
    return Math.max(highs[i] - lows[i], Math.abs(highs[i] - prevClose), Math.abs(lows[i] - prevClose));
  });
  return trs.map((_, i) => {
    if (i < period - 1) return null;
    return trs.slice(i - period + 1, i + 1).reduce((a, b) => a + b, 0) / period;
  });
}

export function generateCandles(symbol: string, days: number): PriceCandle[] {
  const closes = generatePriceSeries(symbol, days);
  const seedBase = symbol.split("").reduce((a, c) => a + c.charCodeAt(0), 0);
  const info = SYMBOLS[symbol] || { basePrice: 100, volatility: 0.02 };

  const highs = closes.map((c, i) => c * (1 + seededRandom(seedBase + i * 13) * info.volatility));
  const lows = closes.map((c, i) => c * (1 - seededRandom(seedBase + i * 17) * info.volatility));
  const opens = closes.map((c, i) => i === 0 ? c : closes[i - 1] * (1 + (seededRandom(seedBase + i * 23) - 0.5) * 0.005));
  const volumes = closes.map((c, i) => Math.floor(seededRandom(seedBase + i * 31) * 5000000 + 500000));

  const sma20 = calculateSMA(closes, 20);
  const sma50 = calculateSMA(closes, 50);
  const ema12 = calculateEMA(closes, 12);
  const ema26 = calculateEMA(closes, 26);
  const rsi = calculateRSI(closes);
  const bollinger = calculateBollinger(closes);

  const macdLine = ema12.map((e12, i) => (e12 !== null && ema26[i] !== null) ? (e12 as number) - (ema26[i] as number) : null);
  const validMacd = macdLine.filter(m => m !== null) as number[];
  const macdEma9 = calculateEMA(validMacd, 9);
  let macdSignalFull: (number | null)[] = new Array(macdLine.length).fill(null);
  let macdIdx = 0;
  for (let i = 0; i < macdLine.length; i++) {
    if (macdLine[i] !== null) {
      macdSignalFull[i] = macdEma9[macdIdx] ?? null;
      macdIdx++;
    }
  }

  const today = new Date();
  return closes.map((close, i) => {
    const d = new Date(today);
    d.setDate(d.getDate() - (days - 1 - i));
    return {
      date: d.toISOString().split("T")[0],
      open: Math.round(opens[i] * 100) / 100,
      high: Math.round(highs[i] * 100) / 100,
      low: Math.round(lows[i] * 100) / 100,
      close: Math.round(close * 100) / 100,
      volume: volumes[i],
      sma20: sma20[i] !== null ? Math.round((sma20[i] as number) * 100) / 100 : null,
      sma50: sma50[i] !== null ? Math.round((sma50[i] as number) * 100) / 100 : null,
      ema12: ema12[i] !== null ? Math.round((ema12[i] as number) * 100) / 100 : null,
      ema26: ema26[i] !== null ? Math.round((ema26[i] as number) * 100) / 100 : null,
      rsi: rsi[i] !== null ? Math.round((rsi[i] as number) * 100) / 100 : null,
      macd: macdLine[i] !== null ? Math.round((macdLine[i] as number) * 100) / 100 : null,
      macdSignal: macdSignalFull[i] !== null ? Math.round((macdSignalFull[i] as number) * 100) / 100 : null,
      bollingerUpper: bollinger.upper[i] !== null ? Math.round((bollinger.upper[i] as number) * 100) / 100 : null,
      bollingerLower: bollinger.lower[i] !== null ? Math.round((bollinger.lower[i] as number) * 100) / 100 : null,
    };
  });
}

export function getLatestIndicators(symbol: string): TechnicalIndicators {
  const candles = generateCandles(symbol, 90);
  const last = candles[candles.length - 1];
  const closes = candles.map(c => c.close);
  const highs = candles.map(c => c.high);
  const lows = candles.map(c => c.low);
  const atr = calculateATR(highs, lows, closes);
  const volSma = calculateSMA(candles.map(c => c.volume), 20);

  return {
    rsi: last.rsi ?? null,
    macd: last.macd ?? null,
    macdSignal: last.macdSignal ?? null,
    macdHistogram: (last.macd !== null && last.macdSignal !== null) ? last.macd - last.macdSignal : null,
    sma20: last.sma20 ?? null,
    sma50: last.sma50 ?? null,
    ema12: last.ema12 ?? null,
    ema26: last.ema26 ?? null,
    bollingerUpper: last.bollingerUpper ?? null,
    bollingerMiddle: last.sma20 ?? null,
    bollingerLower: last.bollingerLower ?? null,
    atr: atr[atr.length - 1] ?? null,
    volume: last.volume,
    volumeSma: volSma[volSma.length - 1] ?? null,
  };
}

export function generateTradingSignal(
  symbol: string,
  strategy: string,
  indicators: TechnicalIndicators,
  currentPrice: number
): { signal: Signal; confidence: number; reasoning: string[] } {
  const reasons: string[] = [];
  let score = 0;
  const weights: number[] = [];

  const { rsi, macd, macdSignal, sma20, sma50, bollingerUpper, bollingerLower, bollingerMiddle, volume, volumeSma } = indicators;

  if (strategy === "momentum") {
    if (rsi !== null) {
      if (rsi < 30) { score += 2; reasons.push(`RSI ${rsi.toFixed(1)} is oversold (< 30), bullish reversal expected`); weights.push(2); }
      else if (rsi < 45) { score += 1; reasons.push(`RSI ${rsi.toFixed(1)} is below neutral, moderate buy signal`); weights.push(1); }
      else if (rsi > 70) { score -= 2; reasons.push(`RSI ${rsi.toFixed(1)} is overbought (> 70), bearish reversal expected`); weights.push(2); }
      else if (rsi > 60) { score -= 1; reasons.push(`RSI ${rsi.toFixed(1)} approaching overbought territory`); weights.push(1); }
      else { reasons.push(`RSI ${rsi.toFixed(1)} is neutral`); weights.push(0); }
    }
    if (macd !== null && macdSignal !== null) {
      if (macd > macdSignal && macd - macdSignal > 0.1) { score += 2; reasons.push(`MACD ${macd.toFixed(2)} crossed above signal line ${macdSignal.toFixed(2)}, bullish`); weights.push(2); }
      else if (macd < macdSignal && macdSignal - macd > 0.1) { score -= 2; reasons.push(`MACD ${macd.toFixed(2)} crossed below signal line ${macdSignal.toFixed(2)}, bearish`); weights.push(2); }
      else { reasons.push(`MACD and signal line converging — no clear momentum`); weights.push(0); }
    }
  } else if (strategy === "mean_reversion") {
    if (bollingerUpper !== null && bollingerLower !== null && bollingerMiddle !== null) {
      if (currentPrice < bollingerLower) { score += 2; reasons.push(`Price $${currentPrice.toFixed(2)} below lower Bollinger Band $${bollingerLower.toFixed(2)}, reversion buy`); weights.push(2); }
      else if (currentPrice > bollingerUpper) { score -= 2; reasons.push(`Price $${currentPrice.toFixed(2)} above upper Bollinger Band $${bollingerUpper.toFixed(2)}, reversion sell`); weights.push(2); }
      else if (currentPrice < bollingerMiddle) { score += 1; reasons.push(`Price below Bollinger midline, mild mean-reversion buy signal`); weights.push(1); }
      else { score -= 0.5; reasons.push(`Price above Bollinger midline, mild mean-reversion sell signal`); weights.push(0.5); }
    }
    if (rsi !== null) {
      if (rsi < 35) { score += 1.5; reasons.push(`RSI ${rsi.toFixed(1)} confirms oversold condition for mean reversion`); weights.push(1.5); }
      else if (rsi > 65) { score -= 1.5; reasons.push(`RSI ${rsi.toFixed(1)} confirms overbought condition for mean reversion`); weights.push(1.5); }
    }
  } else if (strategy === "trend_following") {
    if (sma20 !== null && sma50 !== null) {
      if (currentPrice > sma20 && sma20 > sma50) { score += 2; reasons.push(`Price above SMA20 ($${sma20.toFixed(2)}) > SMA50 ($${sma50.toFixed(2)}), uptrend confirmed`); weights.push(2); }
      else if (currentPrice < sma20 && sma20 < sma50) { score -= 2; reasons.push(`Price below SMA20 ($${sma20.toFixed(2)}) < SMA50 ($${sma50.toFixed(2)}), downtrend confirmed`); weights.push(2); }
      else if (currentPrice > sma50) { score += 1; reasons.push(`Price above long-term SMA50 ($${sma50.toFixed(2)}), weak uptrend`); weights.push(1); }
      else { score -= 1; reasons.push(`Price below long-term SMA50 ($${sma50.toFixed(2)}), weak downtrend`); weights.push(1); }
    }
    if (macd !== null && macdSignal !== null) {
      if (macd > 0 && macd > macdSignal) { score += 1; reasons.push(`Positive MACD above signal confirms bullish trend`); weights.push(1); }
      else if (macd < 0 && macd < macdSignal) { score -= 1; reasons.push(`Negative MACD below signal confirms bearish trend`); weights.push(1); }
    }
  } else if (strategy === "breakout") {
    if (bollingerUpper !== null && bollingerLower !== null) {
      const bandWidth = bollingerUpper - bollingerLower;
      const midBand = (bollingerUpper + bollingerLower) / 2;
      if (currentPrice > bollingerUpper) { score += 2; reasons.push(`Price broke above Bollinger upper band $${bollingerUpper.toFixed(2)}, bullish breakout`); weights.push(2); }
      else if (currentPrice < bollingerLower) { score -= 2; reasons.push(`Price broke below Bollinger lower band $${bollingerLower.toFixed(2)}, bearish breakout`); weights.push(2); }
      else { reasons.push(`Price within Bollinger Bands — no breakout signal yet`); weights.push(0); }
    }
    if (volume !== null && volumeSma !== null) {
      if (volume > volumeSma * 1.5) { score += 1; reasons.push(`Volume ${(volume / 1000000).toFixed(1)}M is 1.5x average — breakout confirmation`); weights.push(1); }
      else { reasons.push(`Volume ${volume !== null ? (volume / 1000000).toFixed(1) : 'N/A'}M is below breakout threshold`); weights.push(0); }
    }
  }

  const totalWeight = weights.reduce((a, b) => a + Math.abs(b), 0) || 1;
  const confidence = Math.min(Math.abs(score) / totalWeight, 1);

  // Patience tuning: require multi-indicator confluence (≥1.5 weight) before
  // committing to a side. Prevents single-trigger entries (e.g. oversold RSI
  // alone) from firing without trend or volume confirmation.
  let signal: Signal = "HOLD";
  if (score >= 1.5) signal = "BUY";
  else if (score <= -1.5) signal = "SELL";

  if (signal === "HOLD") reasons.push("Insufficient signal strength for entry — maintaining current position");

  return { signal, confidence: Math.round(confidence * 100) / 100, reasoning: reasons };
}

export function getSymbolInfo(symbol: string) {
  const info = SYMBOLS[symbol];
  return info || null;
}

export function getAllSymbols() {
  return Object.entries(SYMBOLS).map(([symbol, info]) => ({ symbol, ...info }));
}

/**
 * Recent close prices (oldest → newest) for analysis like flat-range detection.
 */
export function getRecentCloses(symbol: string, n: number): number[] {
  const candles = generateCandles(symbol, Math.max(n, 2));
  return candles.slice(-n).map(c => c.close);
}

export function getCurrentPrice(symbol: string): number {
  const candles = generateCandles(symbol, 2);
  const seedShift = (Date.now() / 1000) | 0;
  const info = SYMBOLS[symbol] || { volatility: 0.015 };
  const base = candles[candles.length - 1].close;
  const noise = (seededRandom(symbol.charCodeAt(0) * 37 + seedShift) - 0.5) * info.volatility * base;
  return Math.round((base + noise) * 100) / 100;
}
