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

interface RunnerState {
  isRunning: boolean;
  intervalMs: number;
  lastRunAt: number | null;
  toggle: () => void;
}

interface CtxShape {
  live: RunnerState;
  paper: RunnerState;
}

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
        const summary = result.trades.map((t) => `${t.symbol}: ${t.action}`).join(" · ");
        toast({
          title: `Live Agent Ran on ${result.symbols.length} asset${result.symbols.length > 1 ? "s" : ""}`,
          description: `${result.executed} executed${result.executed > 0 ? " — " : ""}${summary}`,
        });
        setLiveLastRun(Date.now());
        invalidateLive();
      },
      onError: () => {
        toast({ title: "Execution Failed", description: "Live agent stopped.", variant: "destructive" });
        if (liveTimer.current) {
          clearInterval(liveTimer.current);
          liveTimer.current = null;
        }
        setLiveRunning(false);
      },
    });
  }, [runLive, toast, invalidateLive]);

  const firePaper = useCallback(() => {
    runPaper.mutate(undefined, {
      onSuccess: (result) => {
        const summary = result.trades.map((t) => `${t.symbol}: ${t.action}`).join(" · ");
        toast({
          title: `Paper Agent Ran on ${result.symbols.length} asset${result.symbols.length > 1 ? "s" : ""}`,
          description: `${result.executed} executed${result.executed > 0 ? " — " : ""}${summary}`,
        });
        setPaperLastRun(Date.now());
        invalidatePaper();
      },
      onError: () => {
        toast({ title: "Execution Failed", description: "Paper agent stopped.", variant: "destructive" });
        if (paperTimer.current) {
          clearInterval(paperTimer.current);
          paperTimer.current = null;
        }
        setPaperRunning(false);
      },
    });
  }, [runPaper, toast, invalidatePaper]);

  const fireLiveRef = useRef(fireLive);
  const firePaperRef = useRef(firePaper);
  fireLiveRef.current = fireLive;
  firePaperRef.current = firePaper;

  const toggleLive = useCallback(() => {
    if (liveTimer.current) {
      clearInterval(liveTimer.current);
      liveTimer.current = null;
      setLiveRunning(false);
      toast({ title: "Live Agent Stopped", description: "The trading agent is no longer running." });
      return;
    }
    setLiveRunning(true);
    toast({
      title: "Live Agent Started",
      description: `Trading every ${Math.round(intervalMs / 1000)}s.`,
    });
    fireLiveRef.current();
    liveTimer.current = setInterval(() => fireLiveRef.current(), intervalMs);
  }, [intervalMs, toast]);

  const togglePaper = useCallback(() => {
    if (paperTimer.current) {
      clearInterval(paperTimer.current);
      paperTimer.current = null;
      setPaperRunning(false);
      toast({ title: "Paper Agent Stopped", description: "The simulator agent is no longer running." });
      return;
    }
    setPaperRunning(true);
    toast({
      title: "Paper Agent Started",
      description: `Trading every ${Math.round(intervalMs / 1000)}s.`,
    });
    firePaperRef.current();
    paperTimer.current = setInterval(() => firePaperRef.current(), intervalMs);
  }, [intervalMs, toast]);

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
  };

  return <AgentRunnerContext.Provider value={value}>{children}</AgentRunnerContext.Provider>;
}

export function useAgentRunner(mode: Mode): RunnerState {
  const ctx = useContext(AgentRunnerContext);
  if (!ctx) throw new Error("useAgentRunner must be used inside AgentRunnerProvider");
  return ctx[mode];
}
