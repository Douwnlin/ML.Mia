import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  useRunTradingAgentAll,
  useRunSimulatorAgentAll,
  useGetAgentConfig,
  getTradeHistory,
  getSimulatorTrades,
  getGetPortfolioOverviewQueryKey,
  getGetPositionsQueryKey,
  getGetTradeHistoryQueryKey,
  getGetPerformanceHistoryQueryKey,
  getGetWatchlistQueryKey,
  getGetSimulatorOverviewQueryKey,
  getGetSimulatorPositionsQueryKey,
  getGetSimulatorTradesQueryKey,
} from "@workspace/api-client-react";
import { useToast } from "@/hooks/use-toast";

const TIMING_MS: Record<string, number> = {
  "2s": 2_000,
  "5s": 5_000,
  "15s": 15_000,
  "1m": 60_000,
  "5m": 300_000,
  "15m": 900_000,
  auto: 5_000,
};

type Mode = "live" | "paper";

export type AgentActionKind = "BUY" | "SELL" | "HOLD";
export interface AgentActivityTrade {
  symbol: string;
  action: AgentActionKind;
}
export interface AgentActivityEntry {
  id: string;
  mode: Mode;
  at: number;
  title: string;
  description: string;
  trades?: AgentActivityTrade[];
  variant?: "default" | "destructive";
}

interface RunnerState {
  isRunning: boolean;
  intervalMs: number;
  lastRunAt: number | null;
  toggle: () => void;
}

interface CtxShape {
  live: RunnerState;
  paper: RunnerState;
  activity: AgentActivityEntry[];
  clearActivity: () => void;
  agentStartedAt: number | null;
  agentLastDurationMs: number;
}

const MAX_ACTIVITY = 20;

const AgentRunnerContext = createContext<CtxShape | null>(null);

export function AgentRunnerProvider({ children }: { children: ReactNode }) {
  const { toast } = useToast();
  const qc = useQueryClient();
  const { data: config } = useGetAgentConfig();
  const intervalMs = TIMING_MS[config?.executionTiming ?? "auto"] ?? TIMING_MS.auto;

  const runLive = useRunTradingAgentAll();
  const runPaper = useRunSimulatorAgentAll();

  const [liveRunning, setLiveRunning] = useState(false);
  const [paperRunning, setPaperRunning] = useState(false);
  const [liveLastRun, setLiveLastRun] = useState<number | null>(null);
  const [paperLastRun, setPaperLastRun] = useState<number | null>(null);
  const [activity, setActivity] = useState<AgentActivityEntry[]>([]);
  const [agentStartedAt, setAgentStartedAt] = useState<number | null>(null);
  const [agentLastDurationMs, setAgentLastDurationMs] = useState<number>(0);

  // Track aggregated agent uptime: clock starts when either mode begins, stops
  // (and freezes its last duration) when both modes are idle.
  useEffect(() => {
    const anyRunning = liveRunning || paperRunning;
    if (anyRunning && agentStartedAt === null) {
      setAgentStartedAt(Date.now());
    } else if (!anyRunning && agentStartedAt !== null) {
      setAgentLastDurationMs(Date.now() - agentStartedAt);
      setAgentStartedAt(null);
    }
  }, [liveRunning, paperRunning, agentStartedAt]);

  const pushActivity = useCallback((entry: Omit<AgentActivityEntry, "id" | "at">) => {
    setActivity((prev) => {
      const next: AgentActivityEntry = {
        ...entry,
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        at: Date.now(),
      };
      return [next, ...prev].slice(0, MAX_ACTIVITY);
    });
  }, []);

  const clearActivity = useCallback(() => setActivity([]), []);

  const liveTimer = useRef<ReturnType<typeof setInterval> | null>(null);
  const paperTimer = useRef<ReturnType<typeof setInterval> | null>(null);

  const invalidateLive = useCallback(() => {
    qc.invalidateQueries({ queryKey: getGetPortfolioOverviewQueryKey() });
    qc.invalidateQueries({ queryKey: getGetPositionsQueryKey() });
    qc.invalidateQueries({ queryKey: getGetTradeHistoryQueryKey() });
    qc.invalidateQueries({ queryKey: getGetPerformanceHistoryQueryKey() });
    qc.invalidateQueries({ queryKey: getGetWatchlistQueryKey({ mode: "live" }) });
  }, [qc]);

  const invalidatePaper = useCallback(() => {
    qc.invalidateQueries({ queryKey: getGetSimulatorOverviewQueryKey() });
    qc.invalidateQueries({ queryKey: getGetSimulatorPositionsQueryKey() });
    qc.invalidateQueries({ queryKey: getGetSimulatorTradesQueryKey() });
    qc.invalidateQueries({ queryKey: getGetWatchlistQueryKey({ mode: "paper" }) });
  }, [qc]);

  const fireLive = useCallback(() => {
    runLive.mutate(undefined, {
      onSuccess: (result) => {
        const trades = result.trades.map((t) => ({ symbol: t.symbol, action: t.action as AgentActionKind }));
        const sells = trades.filter((t) => t.action === "SELL").length;
        pushActivity({
          mode: "live",
          title: `Live Agent ran on ${result.symbols.length} asset${result.symbols.length > 1 ? "s" : ""}`,
          description: `${result.executed} executed${sells > 0 ? ` · ${sells} SELL${sells > 1 ? "s" : ""}` : ""}`,
          trades,
        });
        setLiveLastRun(Date.now());
        invalidateLive();
      },
      onError: () => {
        pushActivity({ mode: "live", title: "Execution failed", description: "Live agent stopped.", variant: "destructive" });
        if (liveTimer.current) {
          clearInterval(liveTimer.current);
          liveTimer.current = null;
        }
        setLiveRunning(false);
      },
    });
  }, [runLive, pushActivity, invalidateLive]);

  const firePaper = useCallback(() => {
    runPaper.mutate(undefined, {
      onSuccess: (result) => {
        const trades = result.trades.map((t) => ({ symbol: t.symbol, action: t.action as AgentActionKind }));
        const sells = trades.filter((t) => t.action === "SELL").length;
        pushActivity({
          mode: "paper",
          title: `Paper Agent ran on ${result.symbols.length} asset${result.symbols.length > 1 ? "s" : ""}`,
          description: `${result.executed} executed${sells > 0 ? ` · ${sells} SELL${sells > 1 ? "s" : ""}` : ""}`,
          trades,
        });
        setPaperLastRun(Date.now());
        invalidatePaper();
      },
      onError: () => {
        pushActivity({ mode: "paper", title: "Execution failed", description: "Paper agent stopped.", variant: "destructive" });
        if (paperTimer.current) {
          clearInterval(paperTimer.current);
          paperTimer.current = null;
        }
        setPaperRunning(false);
      },
    });
  }, [runPaper, pushActivity, invalidatePaper]);

  const fireLiveRef = useRef(fireLive);
  const firePaperRef = useRef(firePaper);
  fireLiveRef.current = fireLive;
  firePaperRef.current = firePaper;

  const API_BASE = `${import.meta.env.BASE_URL}api`;

  const triggerGracefulStop = useCallback(
    async (mode: Mode) => {
      try {
        const path = mode === "live" ? "trading/stop" : "simulator/stop";
        await fetch(`${API_BASE}/${path}`, { method: "POST" });
        pushActivity({
          mode,
          title: `${mode === "live" ? "Live" : "Paper"} Agent stopping — closing positions`,
          description:
            "Waiting up to 2 min for take-profit; then a 1-min exit window selling at the closest-to-zero loss. Forced market close after that.",
        });
      } catch {
        pushActivity({
          mode,
          title: "Graceful stop failed to start",
          description: "Could not reach the API. Positions remain open.",
          variant: "destructive",
        });
      }
    },
    [API_BASE, pushActivity],
  );

  const toggleLive = useCallback(() => {
    if (liveTimer.current) {
      clearInterval(liveTimer.current);
      liveTimer.current = null;
      setLiveRunning(false);
      void triggerGracefulStop("live");
      return;
    }
    setLiveRunning(true);
    pushActivity({ mode: "live", title: "Live Agent started", description: `Trading every ${Math.round(intervalMs / 1000)}s.` });
    fireLiveRef.current();
    liveTimer.current = setInterval(() => fireLiveRef.current(), intervalMs);
  }, [intervalMs, pushActivity, triggerGracefulStop]);

  const togglePaper = useCallback(() => {
    if (paperTimer.current) {
      clearInterval(paperTimer.current);
      paperTimer.current = null;
      setPaperRunning(false);
      void triggerGracefulStop("paper");
      return;
    }
    setPaperRunning(true);
    pushActivity({ mode: "paper", title: "Paper Agent started", description: `Trading every ${Math.round(intervalMs / 1000)}s.` });
    firePaperRef.current();
    paperTimer.current = setInterval(() => firePaperRef.current(), intervalMs);
  }, [intervalMs, pushActivity, triggerGracefulStop]);

  // Re-arm intervals if executionTiming changes mid-run
  useEffect(() => {
    if (liveRunning && liveTimer.current) {
      clearInterval(liveTimer.current);
      liveTimer.current = setInterval(() => fireLiveRef.current(), intervalMs);
    }
    if (paperRunning && paperTimer.current) {
      clearInterval(paperTimer.current);
      paperTimer.current = setInterval(() => firePaperRef.current(), intervalMs);
    }
  }, [intervalMs, liveRunning, paperRunning]);

  // Cleanup on unmount only
  useEffect(() => () => {
    if (liveTimer.current) clearInterval(liveTimer.current);
    if (paperTimer.current) clearInterval(paperTimer.current);
  }, []);

  // Poll for SELL executions from any source (TP/SL sweeps, manual sells, risk-monitor)
  const lastSellLiveId = useRef<number | null>(null);
  const lastSellPaperId = useRef<number | null>(null);
  const sellPollInit = useRef(false);

  useEffect(() => {
    let cancelled = false;

    async function checkSells() {
      try {
        const [liveTrades, paperTrades] = await Promise.all([
          getTradeHistory({ limit: 25 }),
          getSimulatorTrades({ limit: 25 }),
        ]);
        if (cancelled) return;

        const newestLive = liveTrades[0]?.id ?? null;
        const newestPaper = paperTrades[0]?.id ?? null;

        if (!sellPollInit.current) {
          lastSellLiveId.current = newestLive;
          lastSellPaperId.current = newestPaper;
          sellPollInit.current = true;
          return;
        }

        const newLiveSells = liveTrades.filter((t) =>
          t.action === "SELL" && (lastSellLiveId.current === null || t.id > lastSellLiveId.current)
        );
        const newPaperSells = paperTrades.filter((t) =>
          t.action === "SELL" && (lastSellPaperId.current === null || t.id > lastSellPaperId.current)
        );

        if (newestLive !== null) lastSellLiveId.current = Math.max(lastSellLiveId.current ?? 0, newestLive);
        if (newestPaper !== null) lastSellPaperId.current = Math.max(lastSellPaperId.current ?? 0, newestPaper);

        for (const t of [...newLiveSells].reverse()) {
          const reason = String(t.reasoning ?? "");
          const trigger = reason.includes("Take-profit") ? "Take-profit" :
                         reason.includes("Stop-loss") ? "Stop-loss" :
                         reason.toLowerCase().includes("manual") ? "Manual" : "Closed";
          const pnlStr = typeof t.pnl === "number" ? ` · PnL ${t.pnl >= 0 ? "+" : ""}$${t.pnl.toFixed(2)}` : "";
          pushActivity({
            mode: "live",
            title: `${trigger} SELL ${t.symbol}`,
            description: `Sold ${t.quantity} @ $${t.price.toFixed(2)}${pnlStr}`,
            trades: [{ symbol: t.symbol, action: "SELL" }],
          });
        }
        for (const t of [...newPaperSells].reverse()) {
          const reason = String(t.reasoning ?? "");
          const trigger = reason.includes("Take-profit") ? "Take-profit" :
                         reason.includes("Stop-loss") ? "Stop-loss" :
                         reason.toLowerCase().includes("manual") ? "Manual" : "Closed";
          const pnlStr = typeof t.pnl === "number" ? ` · PnL ${t.pnl >= 0 ? "+" : ""}$${t.pnl.toFixed(2)}` : "";
          pushActivity({
            mode: "paper",
            title: `${trigger} SELL ${t.symbol}`,
            description: `Sold ${t.quantity} @ $${t.price.toFixed(2)}${pnlStr}`,
            trades: [{ symbol: t.symbol, action: "SELL" }],
          });
        }
      } catch {
        // ignore polling failures silently
      }
    }

    checkSells();
    const id = setInterval(checkSells, 2000);
    return () => { cancelled = true; clearInterval(id); };
  }, [pushActivity]);

  // ── Auto-swap activity poller ────────────────────────────────────────────
  // Watches the parameter-changes audit log for asset-rotation auto-swap
  // events and surfaces clean activity entries like "Swapped AAPL → VOO".
  // Mirrors the SELL poller pattern: tracks last seen change id per mode and
  // skips backfill on first poll so old swaps don't flood the feed.
  const lastSwapLiveId = useRef<number | null>(null);
  const lastSwapPaperId = useRef<number | null>(null);
  const swapPollInit = useRef(false);
  useEffect(() => {
    let cancelled = false;
    const url = `${import.meta.env.BASE_URL}api/learning/changes?limit=50`;
    async function checkSwaps() {
      try {
        const r = await fetch(url);
        if (!r.ok) return;
        const data: { changes?: Array<{ id: number; paramKey: string; metadata?: { mode?: string; dropped?: string[]; added?: string[] } }> } = await r.json();
        if (cancelled) return;
        const swaps = (data.changes ?? []).filter((c) => c.paramKey?.startsWith("auto-swap:"));
        if (swaps.length === 0) return;
        // changes endpoint returns newest-first
        const newestLive = swaps.find((s) => s.metadata?.mode === "live")?.id ?? null;
        const newestPaper = swaps.find((s) => s.metadata?.mode === "paper")?.id ?? null;
        if (!swapPollInit.current) {
          lastSwapLiveId.current = newestLive;
          lastSwapPaperId.current = newestPaper;
          swapPollInit.current = true;
          return;
        }
        const newSwaps = swaps.filter((s) => {
          const cap = s.metadata?.mode === "live" ? lastSwapLiveId.current : lastSwapPaperId.current;
          return cap === null || s.id > (cap ?? 0);
        });
        if (newestLive !== null) lastSwapLiveId.current = Math.max(lastSwapLiveId.current ?? 0, newestLive);
        if (newestPaper !== null) lastSwapPaperId.current = Math.max(lastSwapPaperId.current ?? 0, newestPaper);
        // Push oldest-first so the newest ends up at the top of the feed.
        for (const s of [...newSwaps].reverse()) {
          const mode = (s.metadata?.mode === "live" ? "live" : "paper") as Mode;
          const dropped = s.metadata?.dropped ?? [];
          const added = s.metadata?.added ?? [];
          if (dropped.length === 0 && added.length === 0) continue;
          // Build clean "X → Y" pairs when counts match; otherwise list both sides.
          let title: string;
          if (dropped.length === added.length && dropped.length > 0) {
            const pairs = dropped.map((d, i) => `${d} → ${added[i]}`).join(", ");
            title = `Swapped ${pairs}`;
          } else if (added.length > 0 && dropped.length === 0) {
            title = `Added ${added.join(", ")}`;
          } else if (dropped.length > 0 && added.length === 0) {
            title = `Dropped ${dropped.join(", ")}`;
          } else {
            title = `Swapped ${dropped.join(",")} → ${added.join(",")}`;
          }
          pushActivity({
            mode,
            title,
            description: "Asset rotation auto-swap",
          });
        }
      } catch {
        // ignore polling failures silently
      }
    }
    checkSwaps();
    const id = setInterval(checkSwaps, 5000);
    return () => { cancelled = true; clearInterval(id); };
  }, [pushActivity]);

  const value: CtxShape = {
    live: { isRunning: liveRunning, intervalMs, lastRunAt: liveLastRun, toggle: toggleLive },
    paper: { isRunning: paperRunning, intervalMs, lastRunAt: paperLastRun, toggle: togglePaper },
    activity,
    clearActivity,
    agentStartedAt,
    agentLastDurationMs,
  };

  return <AgentRunnerContext.Provider value={value}>{children}</AgentRunnerContext.Provider>;
}

export function useAgentRunner(mode: Mode): RunnerState {
  const ctx = useContext(AgentRunnerContext);
  if (!ctx) throw new Error("useAgentRunner must be used inside AgentRunnerProvider");
  return ctx[mode];
}

export function useAgentActivity(): { activity: AgentActivityEntry[]; clear: () => void } {
  const ctx = useContext(AgentRunnerContext);
  if (!ctx) throw new Error("useAgentActivity must be used inside AgentRunnerProvider");
  return { activity: ctx.activity, clear: ctx.clearActivity };
}

export function useAgentUptime(): { startedAt: number | null; lastDurationMs: number } {
  const ctx = useContext(AgentRunnerContext);
  if (!ctx) throw new Error("useAgentUptime must be used inside AgentRunnerProvider");
  return { startedAt: ctx.agentStartedAt, lastDurationMs: ctx.agentLastDurationMs };
}
