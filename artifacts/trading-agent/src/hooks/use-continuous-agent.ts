import { useCallback, useEffect, useRef, useState } from "react";

const TIMING_MS: Record<string, number> = {
  "2s": 2_000,
  "5s": 5_000,
  "15s": 15_000,
  "1m": 60_000,
  "5m": 300_000,
  "15m": 900_000,
  auto: 5_000,
};

interface RunFn {
  (onSuccess?: () => void, onError?: () => void): void;
}

export function useContinuousAgent(executionTiming: string | undefined, runOnce: RunFn) {
  const [isRunning, setIsRunning] = useState(false);
  const [lastRunAt, setLastRunAt] = useState<number | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const runRef = useRef(runOnce);
  runRef.current = runOnce;

  const intervalMs = TIMING_MS[executionTiming ?? "auto"] ?? TIMING_MS.auto;

  const fire = useCallback(() => {
    runRef.current(
      () => setLastRunAt(Date.now()),
      () => {
        if (timerRef.current) {
          clearInterval(timerRef.current);
          timerRef.current = null;
        }
        setIsRunning(false);
      },
    );
  }, []);

  const start = useCallback(() => {
    if (timerRef.current) return;
    setIsRunning(true);
    fire();
    timerRef.current = setInterval(fire, intervalMs);
  }, [fire, intervalMs]);

  const stop = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setIsRunning(false);
  }, []);

  useEffect(() => {
    if (!isRunning || !timerRef.current) return;
    clearInterval(timerRef.current);
    timerRef.current = setInterval(fire, intervalMs);
  }, [intervalMs, fire, isRunning]);

  useEffect(() => () => {
    if (timerRef.current) clearInterval(timerRef.current);
  }, []);

  return { isRunning, lastRunAt, intervalMs, start, stop };
}
