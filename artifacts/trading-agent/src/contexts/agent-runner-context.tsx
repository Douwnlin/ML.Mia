import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  useRunTradingAgentAll,
  useRunSimulatorAgentAll,
  useGetAgentConfig,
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
    qc.invalidateQueries({ queryKey: getGetWatchlistQueryKey() });
  }, [qc]);

  const invalidatePaper = useCallback(() => {
    qc.invalidateQueries({ queryKey: getGetSimulatorOverviewQueryKey() });
    qc.invalidateQueries({ queryKey: getGetSimulatorPositionsQueryKey() });
    qc.invalidateQueries({ queryKey: getGetSimulatorTradesQueryKey() });
    qc.invalidateQueries({ queryKey: getGetWatchlistQueryKey() });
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

  const toggleLive = useCallback(() => {
    if (liveTimer.current) {
      clearInterval(liveTimer.current);
      liveTimer.current = null;
      setLiveRunning(false);
      pushActivity({ mode: "live", title: "Live Agent stopped", description: "The trading agent is no longer running." });
      return;
    }
    setLiveRunning(true);
    pushActivity({ mode: "live", title: "Live Agent started", description: `Trading every ${Math.round(intervalMs / 1000)}s.` });
    fireLiveRef.current();
    liveTimer.current = setInterval(() => fireLiveRef.current(), intervalMs);
  }, [intervalMs, pushActivity]);

  const togglePaper = useCallback(() => {
    if (paperTimer.current) {
      clearInterval(paperTimer.current);
      paperTimer.current = null;
      setPaperRunning(false);
      pushActivity({ mode: "paper", title: "Paper Agent stopped", description: "The simulator agent is no longer running." });
      return;
    }
    setPaperRunning(true);
    pushActivity({ mode: "paper", title: "Paper Agent started", description: `Trading every ${Math.round(intervalMs / 1000)}s.` });
    firePaperRef.current();
    paperTimer.current = setInterval(() => firePaperRef.current(), intervalMs);
  }, [intervalMs, pushActivity]);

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

  const value: CtxShape = {
    live: { isRunning: liveRunning, intervalMs, lastRunAt: liveLastRun, toggle: toggleLive },
    paper: { isRunning: paperRunning, intervalMs, lastRunAt: paperLastRun, toggle: togglePaper },
    activity,
    clearActivity,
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
