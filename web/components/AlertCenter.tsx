"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { safeGetJson } from "@/lib/apiClient";
import { probeBackendHealth } from "@/lib/apiHealth";

type AlertItem = {
  time: string;
  message: string;
  level: "INFO" | "TRADE" | "WARNING" | "ERROR" | "CRITICAL";
  meta?: Record<string, unknown>;
};

const LEVELS: Array<AlertItem["level"] | "ALL"> = ["ALL", "INFO", "TRADE", "WARNING", "ERROR", "CRITICAL"];

export default function AlertCenter() {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [filter, setFilter] = useState<(typeof LEVELS)[number]>("ALL");
  const [toast, setToast] = useState<AlertItem | null>(null);
  const [backendOk, setBackendOk] = useState(true);
  const lastSeenRef = useRef<string>("");
  const audioContextRef = useRef<AudioContext | null>(null);

  const playSound = (level: AlertItem["level"]) => {
    if (typeof window === "undefined") {
      return;
    }
    const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
    if (!AudioCtx) {
      return;
    }
    if (!audioContextRef.current) {
      audioContextRef.current = new AudioCtx();
    }
    const ctx = audioContextRef.current;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = level === "CRITICAL" ? "square" : "sine";
    osc.frequency.value = level === "CRITICAL" ? 900 : level === "ERROR" ? 740 : 620;
    gain.gain.value = 0.0001;
    osc.connect(gain);
    gain.connect(ctx.destination);
    const now = ctx.currentTime;
    gain.gain.exponentialRampToValueAtTime(0.05, now + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.23);
    osc.start(now);
    osc.stop(now + 0.24);
  };

  const loadAlerts = async () => {
    const data = await safeGetJson<AlertItem[]>("/alerts", []);
    setAlerts(Array.isArray(data) ? data : []);
  };

  useEffect(() => {
    void loadAlerts();
    const id = window.setInterval(() => void loadAlerts(), 3000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const ping = async () => {
      const ok = await probeBackendHealth(4000);
      setBackendOk(ok);
    };
    void ping();
    const hid = window.setInterval(() => void ping(), 8000);
    return () => clearInterval(hid);
  }, []);

  useEffect(() => {
    const latest = alerts[alerts.length - 1];
    if (!latest) {
      return;
    }
    const signature = `${latest.time}|${latest.level}|${latest.message}`;
    if (!lastSeenRef.current) {
      lastSeenRef.current = signature;
      return;
    }
    if (signature === lastSeenRef.current) {
      return;
    }
    lastSeenRef.current = signature;
    setToast(latest);
    if (latest.level !== "INFO") {
      playSound(latest.level);
    }
    const timer = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(timer);
  }, [alerts]);

  const filtered = useMemo(() => alerts.filter((a) => filter === "ALL" || a.level === filter), [alerts, filter]);

  const levelClass = (level: AlertItem["level"]) => {
    if (level === "CRITICAL") {
      return "animate-pulse text-red-300";
    }
    if (level === "ERROR") {
      return "text-red-400";
    }
    if (level === "WARNING") {
      return "text-yellow-400";
    }
    if (level === "TRADE") {
      return "text-green-400";
    }
    return "text-gray-300";
  };

  return (
    <div className="relative flex h-full min-h-0 flex-col p-2 text-xs">
      <p className="mb-2 text-sm text-gray-400">Alert Center</p>
      {!backendOk ? (
        <p className="mb-2 rounded border border-amber-700/80 bg-amber-950/40 px-2 py-1 text-[11px] text-amber-200">
          API unreachable — start FastAPI (port 8000) or check NEXT_PUBLIC_API_* / proxy. Alerts paused.
        </p>
      ) : null}
      <div className="mb-2 flex flex-wrap gap-1">
        {LEVELS.map((level) => (
          <button
            type="button"
            key={level}
            onClick={() => setFilter(level)}
            className={`rounded px-2 py-1 text-[11px] ${filter === level ? "bg-blue-600" : "bg-gray-700"}`}
          >
            {level}
          </button>
        ))}
      </div>
      <div className="h-full min-h-0 space-y-2 overflow-y-auto">
        {filtered.length ? (
          filtered.map((alert, idx) => (
            <div key={`${alert.time}-${idx}`} className="rounded bg-[#1f2937] p-2">
              <p className="text-xs text-gray-400">{alert.time}</p>
              <p className={levelClass(alert.level)}>
                [{alert.level}] {alert.message}
              </p>
            </div>
          ))
        ) : (
          <p className="text-gray-400">No alerts for this filter.</p>
        )}
      </div>
      {toast ? (
        <div className="pointer-events-none absolute right-2 top-2 z-30 max-w-[300px] rounded bg-red-700/95 px-3 py-2 text-xs text-white shadow-xl">
          [{toast.level}] {toast.message}
        </div>
      ) : null}
    </div>
  );
}
