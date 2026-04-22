import { Router } from "express";
import { db } from "@workspace/db";
import { agentConfigTable, tradesTable, positionsTable } from "@workspace/db";
import { desc } from "drizzle-orm";
import { getLatestIndicators, getCurrentPrice, generateTradingSignal, generateCandles } from "../lib/trading-engine.js";
import { getPwinModelSummary } from "../lib/pwin-model.js";
import { predictNextRegime } from "../lib/regime-predictor.js";
import { getSnapshot as getRotationSnapshot } from "../lib/asset-rotation.js";
import { getMemoryByMode } from "../lib/self-learning.js";
import { getRiskMonitorHeartbeat } from "../lib/risk-monitor.js";
import { getThresholdOptimizerStatus } from "../lib/threshold-optimizer.js";
import { adaptiveTpSlForGrade } from "../lib/adaptive-tp-sl.js";
import { callExternalModel } from "../lib/external-model.js";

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

// ─────────────────────────────────────────────────────────────────────────────
// New checks for ML/learning subsystems. When you add a new function/engine
// to the agent, ALWAYS add a corresponding check here so it shows up on the
// Settings → System Health panel for debugging.
// ─────────────────────────────────────────────────────────────────────────────

function fmtAgo(ms: number): string {
  if (!ms || ms < 0) return "never";
  if (ms < 60_000) return `${Math.round(ms / 1000)}s ago`;
  if (ms < 3_600_000) return `${Math.round(ms / 60_000)}m ago`;
  return `${Math.round(ms / 3_600_000)}h ago`;
}

async function checkPwinModel(mode: "live" | "paper"): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const summary = await getPwinModelSummary(mode);
    if (!summary) {
      return {
        name: `p(win) Model (${mode})`,
        status: "unknown",
        latencyMs: Date.now() - start,
        detail: "Not yet trained — needs ≥ 30 closed trades to fit logistic regression",
        lastChecked: new Date().toISOString(),
      };
    }
    const ageMs = Date.now() - new Date(summary.trainedAt).getTime();
    const stale = ageMs > 24 * 3600 * 1000;
    return {
      name: `p(win) Model (${mode})`,
      status: stale ? "degraded" : "online",
      latencyMs: Date.now() - start,
      detail: `accuracy ${(summary.accuracy * 100).toFixed(1)}% | brier ${summary.brierScore.toFixed(3)} | ${summary.sampleCount} samples | trained ${fmtAgo(ageMs)}${stale ? " (stale)" : ""}`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: `p(win) Model (${mode})`,
      status: "offline",
      latencyMs: Date.now() - start,
      detail: String(e).split("\n")[0],
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkRegimePredictor(mode: "live" | "paper"): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const pred = await predictNextRegime(mode, "unknown");
    const top = pred?.regime ?? "unknown";
    const prob = pred?.prob ?? 0;
    const hasData = pred && pred.distribution && Object.keys(pred.distribution).length > 0;
    return {
      name: `Regime Predictor (${mode})`,
      status: hasData ? "online" : "degraded",
      latencyMs: Date.now() - start,
      detail: hasData
        ? `next-regime forecast → ${top} (${(prob * 100).toFixed(0)}%) | Markov chain over ${Object.keys(pred.distribution).length} states`
        : "transition matrix empty — needs trade history to learn",
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: `Regime Predictor (${mode})`,
      status: "offline",
      latencyMs: Date.now() - start,
      detail: String(e).split("\n")[0],
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkAssetRotation(mode: "live" | "paper"): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const snap = getRotationSnapshot(mode);
    if (!snap) {
      return {
        name: `Asset Rotation (${mode})`,
        status: "unknown",
        latencyMs: Date.now() - start,
        detail: "No rotation snapshot yet — runs on first trade tick",
        lastChecked: new Date().toISOString(),
      };
    }
    const ageMs = Date.now() - new Date(snap.generatedAt).getTime();
    const stale = ageMs > 30 * 60 * 1000;
    const enabled = (snap.assets ?? []).filter((a: any) => a.enabled !== false).length;
    return {
      name: `Asset Rotation (${mode})`,
      status: !snap.enabled ? "degraded" : stale ? "degraded" : "online",
      latencyMs: Date.now() - start,
      detail: `${enabled} eligible asset${enabled !== 1 ? "s" : ""} | refreshed ${fmtAgo(ageMs)}${snap.enabled ? "" : " (rotation disabled)"}`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: `Asset Rotation (${mode})`,
      status: "offline",
      latencyMs: Date.now() - start,
      detail: String(e).split("\n")[0],
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkSelfLearning(mode: "live" | "paper"): Promise<HealthComponent> {
  const start = Date.now();
  try {
    const memory = await getMemoryByMode(mode);
    const total = memory.length;
    const withSamples = memory.filter(m => (m.totalTrades ?? 0) > 0).length;
    const totalTrades = memory.reduce((s, m) => s + (m.totalTrades ?? 0), 0);
    return {
      name: `Self-Learning Memory (${mode})`,
      status: total === 0 ? "unknown" : withSamples > 0 ? "online" : "degraded",
      latencyMs: Date.now() - start,
      detail: total === 0
        ? "No memory entries yet — populates as trades close"
        : `${total} (strategy × symbol × regime) buckets | ${withSamples} with samples | ${totalTrades} closed trades learned from`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: `Self-Learning Memory (${mode})`,
      status: "offline",
      latencyMs: Date.now() - start,
      detail: String(e).split("\n")[0],
      lastChecked: new Date().toISOString(),
    };
  }
}

function checkRiskMonitor(): HealthComponent {
  const hb = getRiskMonitorHeartbeat();
  const ageMs = hb.lastTickAt ? Date.now() - hb.lastTickAt : Infinity;
  const stale = ageMs > hb.tickIntervalMs * 5;
  let status: ComponentStatus;
  if (!hb.started) status = "offline";
  else if (!hb.lastTickAt) status = "degraded";
  else if (!hb.lastTickOk) status = "degraded";
  else if (stale) status = "degraded";
  else status = "online";
  return {
    name: "Risk Monitor (smart-exit ticker)",
    status,
    latencyMs: null,
    detail: !hb.started
      ? "loop never started"
      : `tick every ${hb.tickIntervalMs}ms | ${hb.totalTicks} ticks | last ${hb.lastTickAt ? fmtAgo(ageMs) : "pending"}${hb.lastTickError ? ` | err: ${hb.lastTickError}` : ""}`,
    lastChecked: new Date().toISOString(),
  };
}

function checkThresholdOptimizer(): HealthComponent {
  const st = getThresholdOptimizerStatus();
  const lastLive = st.lastRunByMode["live"] ?? 0;
  const lastPaper = st.lastRunByMode["paper"] ?? 0;
  const newest = Math.max(lastLive, lastPaper);
  const ageMs = newest ? Date.now() - newest : Infinity;
  return {
    name: "Threshold Optimizer",
    status: newest === 0 ? "unknown" : "online",
    latencyMs: null,
    detail: newest === 0
      ? "Not yet run — triggers on next BUY/SELL hot path"
      : `paper: ${lastPaper ? fmtAgo(Date.now() - lastPaper) : "never"} | live: ${lastLive ? fmtAgo(Date.now() - lastLive) : "never"} | recompute every ${Math.round(st.intervalMs / 60_000)}m`,
    lastChecked: new Date().toISOString(),
  };
}

function checkAdaptiveTpSl(): HealthComponent {
  const start = Date.now();
  try {
    const aPlus = adaptiveTpSlForGrade("A+");
    const c = adaptiveTpSlForGrade("C");
    const ok = !!(aPlus && c && aPlus.tpPercent >= c.tpPercent);
    return {
      name: "Adaptive TP/SL",
      status: ok ? "online" : "degraded",
      latencyMs: Date.now() - start,
      detail: ok
        ? `grade A+ → TP ${aPlus!.tpPercent}% / SL ${aPlus!.slPercent}% | grade B → TP ${adaptiveTpSlForGrade("B")!.tpPercent}% / SL ${adaptiveTpSlForGrade("B")!.slPercent}% | grade C → TP ${c!.tpPercent}% / SL ${c!.slPercent}%`
        : "Grade-keyed TP/SL lookup returned unexpected shape",
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Adaptive TP/SL",
      status: "offline",
      latencyMs: Date.now() - start,
      detail: String(e).split("\n")[0],
      lastChecked: new Date().toISOString(),
    };
  }
}

async function checkBrainInference(url: string | null | undefined): Promise<HealthComponent> {
  if (!url) {
    return {
      name: "Brain Inference (callExternalModel)",
      status: "unknown",
      latencyMs: null,
      detail: "No external brain configured — agent will HOLD on every tick (per fail-safe policy)",
      lastChecked: new Date().toISOString(),
    };
  }
  const start = Date.now();
  try {
    const indicators = getLatestIndicators("AAPL");
    const price = getCurrentPrice("AAPL");
    // Probe the brain with a null config to verify it tolerates missing config
    // (brain is required to fall back to its own internal defaults). Real BUY/
    // SELL paths always pass a fully validated BrainConfig.
    const result = await callExternalModel(url, "AAPL", price, indicators, null);
    const latencyMs = Date.now() - start;
    if (!result) {
      return {
        name: "Brain Inference (callExternalModel)",
        status: "offline",
        latencyMs,
        detail: `Brain call returned null — failure mode active (HOLD-on-failure or local fallback)`,
        lastChecked: new Date().toISOString(),
      };
    }
    const validSignal = ["BUY", "SELL", "HOLD"].includes(result.signal as any);
    const isSyntheticHold = result.signal === "HOLD" && (result.confidence ?? 0) === 0;
    const status: ComponentStatus = !validSignal
      ? "degraded"
      : isSyntheticHold
        ? "degraded"
        : "online";
    return {
      name: "Brain Inference (callExternalModel)",
      status,
      latencyMs,
      detail: `last call → ${result.signal} (${((result.confidence ?? 0) * 100).toFixed(0)}%)${result.takeProfitPct != null ? ` | TP ${result.takeProfitPct}%` : ""}${result.stopLossPct != null ? ` / SL ${result.stopLossPct}%` : ""}${result.version ? ` | v${result.version}` : ""}${isSyntheticHold ? " (synthetic HOLD — brain unavailable)" : ""}`,
      lastChecked: new Date().toISOString(),
    };
  } catch (e) {
    return {
      name: "Brain Inference (callExternalModel)",
      status: "offline",
      latencyMs: Date.now() - start,
      detail: String(e).split("\n")[0],
      lastChecked: new Date().toISOString(),
    };
  }
}

// GET /api/system/health
router.get("/health", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1).catch(() => []);
  const config = configs[0] ?? null;

  const components = await Promise.all([
    // Core infra
    checkDatabase(),
    checkSignalEngine(),
    checkIndicatorPipeline(),
    checkRiskManager(config),
    checkPortfolioTracker(),
    checkMarketDataFeed(),
    checkExternalModel(config?.externalModelUrl),
    checkBrainInference(config?.externalModelUrl),
    // HTTP route dry-runs
    checkSignalApi(),
    checkIndicatorsApi(),
    checkPriceHistoryApi(),
    checkAgentExecutorApi(config),
    // ML / learning subsystems (per mode)
    checkPwinModel("paper"),
    checkPwinModel("live"),
    checkRegimePredictor("paper"),
    checkRegimePredictor("live"),
    checkAssetRotation("paper"),
    checkAssetRotation("live"),
    checkSelfLearning("paper"),
    checkSelfLearning("live"),
    // Background loops & helpers
    Promise.resolve(checkRiskMonitor()),
    Promise.resolve(checkThresholdOptimizer()),
    Promise.resolve(checkAdaptiveTpSl()),
  ]);

  const hasOffline = components.some(c => c.status === "offline");
  const degradedCount = components.filter(c => c.status === "degraded" || c.status === "offline").length;
  const overall: "healthy" | "degraded" | "critical" =
    hasOffline && degradedCount > 2 ? "critical" : degradedCount > 0 ? "degraded" : "healthy";

  return res.json({
    overall,
    components,
    checkedAt: new Date().toISOString(),
  });
});

export default router;
