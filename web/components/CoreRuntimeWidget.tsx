"use client";

import { useEffect, useMemo, useState } from "react";

import { apiClient } from "@/lib/apiClient";

type Status = "ONLINE" | "IDLE" | "OFFLINE" | "ERROR";

type FnRow = {
  name: string;
  group?: string;
  status: Status;
  lastCalled?: number;
  success?: boolean;
  error?: string | null;
  latency?: number | null;
};

type Payload = {
  functions: FnRow[];
  pipeline: string;
  stale_ms?: number;
  fresh_online_ms?: number;
  now_ms?: number;
  /** Present when the server used a fallback payload (see backend /runtime-health). */
  snapshot_error?: string;
};

const GROUP_ORDER = [
  "Brain",
  "Scanner + Data",
  "Decision stack",
  "Execution",
  "Risk",
  "WebSocket / UI sync",
];

function statusClass(s: Status | string): string {
  if (s === "ONLINE") return "text-emerald-400";
  if (s === "IDLE") return "text-amber-400";
  if (s === "ERROR") return "text-orange-400";
  return "text-red-400";
}

export default function CoreRuntimeWidget() {
  const [data, setData] = useState<Payload | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await apiClient.get<Payload>("/runtime-health");
        if (!cancelled) {
          setData(res.data);
          setErr(null);
        }
      } catch (e: unknown) {
        if (!cancelled) {
          setErr(e instanceof Error ? e.message : "Request failed");
        }
      }
    };
    load();
    const i = window.setInterval(load, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(i);
    };
  }, []);

  const grouped = useMemo(() => {
    const rows = data?.functions ?? [];
    const map = new Map<string, FnRow[]>();
    for (const fn of rows) {
      const g = fn.group || "Other";
      if (!map.has(g)) map.set(g, []);
      map.get(g)!.push(fn);
    }
    const ordered: { label: string; items: FnRow[] }[] = [];
    for (const label of GROUP_ORDER) {
      const items = map.get(label);
      if (items?.length) ordered.push({ label, items });
      map.delete(label);
    }
    Array.from(map.entries()).forEach(([label, items]) => {
      if (items.length) ordered.push({ label, items });
    });
    return ordered;
  }, [data?.functions]);

  const pipelineBroken = data?.pipeline === "PIPELINE_BROKEN";

  return (
    <div className="flex h-full min-h-0 flex-col rounded-xl border border-gray-800 bg-[#121826] p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium text-gray-200">Core runtime</h2>
        {pipelineBroken ? (
          <span className="rounded bg-red-950/80 px-2 py-0.5 text-xs font-semibold text-red-300">PIPELINE BROKEN</span>
        ) : data?.pipeline && data.pipeline !== "OK" ? (
          <span className="text-xs text-gray-500">{data.pipeline}</span>
        ) : null}
      </div>
      {err ? <p className="text-xs text-red-400">{err}</p> : null}
      {!err && data?.snapshot_error ? (
        <p className="text-xs text-amber-400" title={data.snapshot_error}>
          Health snapshot degraded — see server logs ({data.snapshot_error.slice(0, 120)}
          {data.snapshot_error.length > 120 ? "…" : ""})
        </p>
      ) : null}
      <div className="mia-inset-scroll min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
        {grouped.map((section) => (
          <div key={section.label}>
            <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-gray-500">{section.label}</p>
            <ul className="space-y-1">
              {section.items.map((fn) => (
                <li key={fn.name} className="flex items-center justify-between gap-2 text-xs">
                  <span className="truncate font-mono text-gray-300" title={fn.error || undefined}>
                    {fn.name}
                  </span>
                  <span className={`shrink-0 ${statusClass(fn.status)}`}>{fn.status}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
        {!grouped.length && !err ? (
          <p className="text-xs text-gray-500">Loading pipeline health…</p>
        ) : null}
      </div>
    </div>
  );
}
