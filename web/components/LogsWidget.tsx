"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { safeGetJson } from "@/lib/apiClient";

type LogItem = {
  time: string;
  message: string;
  level: "INFO" | "TRADE" | "WARNING" | "ERROR" | "CRITICAL";
};

export default function LogsWidget() {
  const [logs, setLogs] = useState<LogItem[]>([]);
  const [filter, setFilter] = useState<"ALL" | "INFO" | "TRADE" | "WARNING" | "ERROR" | "CRITICAL">("ALL");
  const [search, setSearch] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const lastSeenRef = useRef<string>("");

  const loadLogs = async () => {
    const data = await safeGetJson<LogItem[]>("/logs", []);
    setLogs(Array.isArray(data) ? data : []);
  };

  useEffect(() => {
    void loadLogs();
    const id = window.setInterval(() => void loadLogs(), 2000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined" || !("Notification" in window)) {
      return;
    }
    if (Notification.permission === "default") {
      void Notification.requestPermission();
    }
  }, []);

  useEffect(() => {
    if (!containerRef.current) {
      return;
    }
    containerRef.current.scrollTo({
      top: containerRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [logs]);

  useEffect(() => {
    if (typeof window === "undefined" || !("Notification" in window)) {
      return;
    }
    const latest = logs[logs.length - 1];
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
    const shouldNotify =
      latest.level === "CRITICAL" ||
      latest.level === "TRADE" ||
      latest.level === "ERROR" ||
      (latest.level === "WARNING" && latest.message.toLowerCase().includes("failsafe"));
    if (!shouldNotify || Notification.permission !== "granted") {
      return;
    }
    new Notification("Mia Alert", {
      body: latest.message,
    });
  }, [logs]);

  const getColor = (level: string) => {
    switch (level) {
      case "CRITICAL":
        return "animate-pulse text-red-300";
      case "ERROR":
        return "text-red-400";
      case "WARNING":
        return "text-yellow-400";
      case "TRADE":
        return "text-green-400";
      default:
        return "text-gray-300";
    }
  };

  const filteredLogs = useMemo(() => {
    const searchLower = search.toLowerCase().trim();
    return logs.filter((log) => {
      const levelMatch = filter === "ALL" || log.level === filter;
      const textMatch = !searchLower || log.message.toLowerCase().includes(searchLower);
      return levelMatch && textMatch;
    });
  }, [filter, logs, search]);

  const latestError = useMemo(() => {
    for (let i = logs.length - 1; i >= 0; i -= 1) {
      if (logs[i].level === "ERROR") {
        return logs[i];
      }
    }
    return null;
  }, [logs]);

  return (
    <div className="flex h-full min-h-0 flex-col p-2 text-xs">
      {latestError ? (
        <div className="mb-2 rounded bg-red-900/70 p-2 text-red-100">
          🚨 {latestError.message}
        </div>
      ) : null}
      <input
        placeholder="Search logs..."
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        className="mb-2 w-full rounded bg-[#0B0F1A] p-1 text-gray-200 outline-none"
      />
      <div className="mb-2 flex flex-wrap gap-1">
        {["ALL", "INFO", "TRADE", "WARNING", "ERROR", "CRITICAL"].map((option) => (
          <button
            type="button"
            key={option}
            onClick={() => setFilter(option as "ALL" | "INFO" | "TRADE" | "WARNING" | "ERROR" | "CRITICAL")}
            className={`rounded px-2 py-1 text-[11px] ${filter === option ? "bg-blue-600" : "bg-gray-700"}`}
          >
            {option}
          </button>
        ))}
      </div>
      <div ref={containerRef} className="mia-inset-scroll h-full min-h-0 overflow-y-auto">
        {filteredLogs.length ? (
          filteredLogs.map((log, idx) => (
            <div key={`${log.time}-${idx}`} className="border-b border-gray-700 py-1">
              <p className="text-gray-400">{log.time}</p>
              <p className={getColor(log.level)}>
                [{log.level}] {log.message}
              </p>
            </div>
          ))
        ) : (
          <p className="text-gray-400">No logs match current filter.</p>
        )}
      </div>
      {logs.length ? (
        <p className="mt-2 text-[11px] text-gray-500">
          Showing {filteredLogs.length} / {logs.length}
        </p>
      ) : (
        <p className="mt-2 text-[11px] text-gray-500">No recent execution logs.</p>
      )}
    </div>
  );
}
