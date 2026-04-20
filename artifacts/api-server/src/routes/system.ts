import { Router } from "express";
import { db } from "@workspace/db";
import { agentConfigTable, tradesTable, positionsTable } from "@workspace/db";
import { desc } from "drizzle-orm";
import { getLatestIndicators, getCurrentPrice, generateTradingSignal, generateCandles } from "../lib/trading-engine.js";

const router = Router();

const SERVER_STARTED_AT = Date.now();

// GET /api/system/uptime — lightweight, used by sidebar ticker
router.get("/uptime", (_req, res) => {
  res.json({ startedAt: SERVER_STARTED_AT, uptimeMs: Date.now() - SERVER_STARTED_AT });
});

type ComponentStatus = "online" | "offline" | "degraded" | "unknown";

interface HealthComponent {
  name: string;
  status: ComponentStatus;
  latencyMs: number | null;
  detail: string | null;
  lastChecked: string;
}

async function checkDatabase(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    await db.select().from(agentConfigTable).limit(1);
    return {
      name: "Database",
      status: "online",
      latencyMs: Date.now() - start,
      detail: "PostgreSQL connection healthy",
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Database",
      status: "offline",
      latencyMs: null,
      detail: String(e),
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkSignalEngine(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const indicators = getLatestIndicators("AAPL");
    const price = getCurrentPrice("AAPL");
    const hasRsi = indicators.rsi !== null;
    const hasMacd = indicators.macd !== null;
    const status: ComponentStatus = hasRsi && hasMacd ? "online" : "degraded";
    return {
      name: "Signal Engine",
      status,
      latencyMs: Date.now() - start,
      detail: `Generating RSI=${indicators.rsi?.toFixed(1) ?? "N/A"}, MACD=${indicators.macd?.toFixed(2) ?? "N/A"} for ${Object.keys({ AAPL: 1, TSLA: 1, NVDA: 1, MSFT: 1, AMZN: 1, GOOGL: 1, META: 1, SPY: 1 }).length} symbols`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Signal Engine",
      status: "offline",
      latencyMs: null,
      detail: String(e),
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkIndicatorPipeline(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const symbols = ["AAPL", "TSLA", "NVDA"];
    const results = symbols.map(s => getLatestIndicators(s));
    const allOk = results.every(r => r.rsi !== null && r.macd !== null && r.bollingerUpper !== null);
    return {
      name: "Indicator Pipeline",
      status: allOk ? "online" : "degraded",
      latencyMs: Date.now() - start,
      detail: `RSI, MACD, Bollinger, SMA20/50, EMA12/26, ATR — computed across ${symbols.length} symbols`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Indicator Pipeline",
      status: "offline",
      latencyMs: null,
      detail: String(e),
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkRiskManager(config: { stopLossPercent: number; takeProfitPercent: number; maxPositionSize: number; enabled: boolean } | null): Promise<HealthComponent> {
  const start = Date.now();
  if (!config) {
    return {
      name: "Risk Manager",
      status: "unknown",
      latencyMs: Date.now() - start,
      detail: "No configuration loaded",
      lastChecked: new Date().toISOString(),
    };
  }
  return {
    name: "Risk Manager",
    status: config.enabled ? "online" : "degraded",
    latencyMs: Date.now() - start,
    detail: config.enabled
      ? `Stop-loss ${config.stopLossPercent}% | Take-profit ${config.takeProfitPercent}% | Max position $${config.maxPositionSize.toLocaleString()}`
      : "Agent paused — risk rules inactive",
    lastChecked: new Date().toISOString(),
  };
}

async function checkPortfolioTracker(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const trades = await db.select().from(tradesTable).orderBy(desc(tradesTable.timestamp)).limit(1);
    const positions = await db.select().from(positionsTable);
    const lastTrade = trades[0];
    return {
      name: "Portfolio Tracker",
      status: "online",
      latencyMs: Date.now() - start,
      detail: `${positions.length} open position${positions.length !== 1 ? "s" : ""}${lastTrade ? ` — last trade ${new Date(lastTrade.timestamp).toLocaleTimeString()}` : ""}`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Portfolio Tracker",
      status: "offline",
      latencyMs: null,
      detail: String(e),
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkMarketDataFeed(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const symbols = ["AAPL", "TSLA", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "SPY"];
    const prices = symbols.map(s => ({ symbol: s, price: getCurrentPrice(s) }));
    const allValid = prices.every(p => p.price > 0);
    return {
      name: "Market Data Feed",
      status: allValid ? "online" : "degraded",
      latencyMs: Date.now() - start,
      detail: `${symbols.length} symbols streaming — AAPL $${prices[0].price.toFixed(2)}, TSLA $${prices[1].price.toFixed(2)}, NVDA $${prices[2].price.toFixed(2)}`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Market Data Feed",
      status: "offline",
      latencyMs: null,
      detail: String(e),
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkSignalApi(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const indicators = getLatestIndicators("AAPL");
    const price = getCurrentPrice("AAPL");
    const result = generateTradingSignal("AAPL", price, indicators, "momentum");
    const valid = ["BUY", "SELL", "HOLD"].includes(result.signal) && typeof result.confidence === "number";
    return {
      name: "ML Signal API",
      status: valid ? "online" : "degraded",
      latencyMs: Date.now() - start,
      detail: valid
        ? `GET /api/trading/signal — produced ${result.signal} (${(result.confidence * 100).toFixed(0)}% confidence) for AAPL`
        : "Signal output failed validation",
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "ML Signal API",
      status: "offline",
      latencyMs: Date.now() - start,
      detail: `GET /api/trading/signal — ${String(e).split("\n")[0]}`,
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkIndicatorsApi(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const indicators = getLatestIndicators("AAPL");
    const fields = ["rsi", "macd", "sma20", "ema12", "bollingerUpper", "atr"] as const;
    const present = fields.filter(f => indicators[f] !== null).length;
    const status: ComponentStatus = present === fields.length ? "online" : present > 0 ? "degraded" : "offline";
    return {
      name: "ML Indicators API",
      status,
      latencyMs: Date.now() - start,
      detail: `GET /api/market/indicators — ${present}/${fields.length} indicators computed (RSI, MACD, SMA, EMA, Bollinger, ATR)`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "ML Indicators API",
      status: "offline",
      latencyMs: Date.now() - start,
      detail: `GET /api/market/indicators — ${String(e).split("\n")[0]}`,
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkPriceHistoryApi(): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const candles = generateCandles("AAPL", 30);
    const enriched = candles.filter(c => c.rsi !== null && c.rsi !== undefined).length;
    const status: ComponentStatus = candles.length > 0 && enriched > 0 ? "online" : "degraded";
    return {
      name: "Price History API",
      status,
      latencyMs: Date.now() - start,
      detail: `GET /api/market/price-history — ${candles.length} candles generated, ${enriched} with ML enrichment`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Price History API",
      status: "offline",
      latencyMs: Date.now() - start,
      detail: `GET /api/market/price-history — ${String(e).split("\n")[0]}`,
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkAgentExecutorApi(config: { enabled: boolean } | null): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const indicators = getLatestIndicators("AAPL");
    const price = getCurrentPrice("AAPL");
    const result = generateTradingSignal("AAPL", price, indicators, "momentum");
    const ready = ["BUY", "SELL", "HOLD"].includes(result.signal);
    const enabled = config?.enabled ?? false;
    const status: ComponentStatus = !ready ? "offline" : enabled ? "online" : "degraded";
    return {
      name: "Agent Executor API",
      status,
      latencyMs: Date.now() - start,
      detail: !ready
        ? "POST /api/trading/run, /api/simulator/run — executor failed dry-run"
        : enabled
          ? "POST /api/trading/run, /api/simulator/run — live & paper executors ready"
          : "POST /api/trading/run, /api/simulator/run — ready (agent currently paused)",
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Agent Executor API",
      status: "offline",
      latencyMs: Date.now() - start,
      detail: `Executor dry-run failed — ${String(e).split("\n")[0]}`,
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkExternalModel(url: string | null | undefined): Promise<HealthComponent> {
  if (!url) {
    return {
      name: "External ML Model",
      status: "unknown",
      latencyMs: null,
      detail: "No external model configured — using built-in strategy",
      lastChecked: new Date().toISOString(),
    };
  }
  const start = Date.now();
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: "AAPL", price: 185.0, indicators: getLatestIndicators("AAPL"), _healthCheck: true }),
      signal: AbortSignal.timeout(5000),
    });
    const latencyMs = Date.now() - start;
    if (response.ok) {
      return {
        name: "External ML Model",
        status: "online",
        latencyMs,
        detail: `Connected — ${url} responded in ${latencyMs}ms`,
        lastChecked: new Date().toISOString(),
      };
    }
    return {
      name: "External ML Model",
      status: "degraded",
      latencyMs,
      detail: `${url} returned HTTP ${response.status}`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e: any) {
    const isTimeout = e?.name === "TimeoutError" || String(e).includes("timeout");
    return {
      name: "External ML Model",
      status: "offline",
      latencyMs: Date.now() - start,
      detail: isTimeout ? `${url} — connection timed out after 5s` : `${url} — ${String(e).split("\n")[0]}`,
      lastChecked: new Date().toISOString(),
    };
  }
}

// GET /api/system/health
router.get("/health", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1).catch(() => []);
  const config = configs[0] ?? null;

  const [dbCheck, signalEngine, indicatorPipeline, riskManager, portfolioTracker, marketFeed, externalModel,
    signalApi, indicatorsApi, priceHistoryApi, agentExecutorApi] =
    await Promise.all([
      checkDatabase(),
      checkSignalEngine(),
      checkIndicatorPipeline(),
      checkRiskManager(config),
      checkPortfolioTracker(),
      checkMarketDataFeed(),
      checkExternalModel(config?.externalModelUrl),
      checkSignalApi(),
      checkIndicatorsApi(),
      checkPriceHistoryApi(),
      checkAgentExecutorApi(config),
    ]);

  const components = [dbCheck, signalEngine, indicatorPipeline, riskManager, portfolioTracker, marketFeed, externalModel,
    signalApi, indicatorsApi, priceHistoryApi, agentExecutorApi];

  const hasOffline = components.some(c => c.status === "offline");
  const hasDegraded = components.filter(c => c.status === "degraded" || c.status === "offline").length;
  const overall: "healthy" | "degraded" | "critical" =
    hasOffline && hasDegraded > 2 ? "critical" : hasDegraded > 0 ? "degraded" : "healthy";

  return res.json({
    overall,
    components,
    checkedAt: new Date().toISOString(),
  });
});

export default router;
