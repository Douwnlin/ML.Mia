"use client";

import type { AccountData } from "@/components/FundControls";

export default function AutoResponseWidget({ account }: { account: AccountData | null }) {
  const snapshot = account?.auto_response_snapshot || {};
  const runtime = account?.runtime_config || {};
  const active = Boolean((snapshot as any)?.active);
  const scenario = String((snapshot as any)?.scenario || "UNKNOWN");
  const lastApplied = ((snapshot as any)?.last_applied as { action?: string; learning_source?: string } | undefined) || {};
  const bestDrawdown = (((snapshot as any)?.best_responses as Record<string, { action?: string; score?: number }> | undefined)?.DRAWDOWN) || {};
  const responses = (((snapshot as any)?.active_responses as Array<{ time?: string; event?: string; action?: string }>) || []).slice(-8).reverse();

  return (
    <div className="space-y-2 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="text-sm text-gray-300">Adaptive System</p>
      <p className={`text-xs ${active ? "text-yellow-400" : "text-green-400"}`}>{active ? "DEFENSIVE MODE ACTIVE" : "NORMAL MODE"}</p>
      <p className="text-xs text-gray-400">Scenario: {scenario}</p>
      <div className="grid grid-cols-2 gap-2 text-xs text-gray-300">
        <p>Size Mult: {Number(runtime.size_multiplier ?? 1).toFixed(2)}</p>
        <p>Conf Min: {Number(runtime.confidence_threshold ?? 0.6).toFixed(2)}</p>
        <p>Cooldown: {Number(runtime.cooldown ?? 300)}s</p>
        <p>Trading: {runtime.trading_enabled === false ? "PAUSED" : "ON"}</p>
      </div>
      <div className="rounded bg-[#1f2937] px-2 py-1 text-xs">
        <p className="text-gray-400">Active Adjustment</p>
        <p className="text-yellow-300">{lastApplied.action || "None"}</p>
        <p className="text-gray-400">Learning Source: {lastApplied.learning_source || "scenario_default"}</p>
      </div>
      <div className="rounded bg-[#1f2937] px-2 py-1 text-xs">
        <p className="text-gray-400">Best Drawdown Response</p>
        {bestDrawdown.action ? (
          <p className="text-green-400">
            {bestDrawdown.action} ({Number(bestDrawdown.score ?? 0).toFixed(2)} avg outcome)
          </p>
        ) : (
          <p className="text-gray-500">Collecting learning history...</p>
        )}
      </div>
      <div className="max-h-40 space-y-1 overflow-y-auto">
        {responses.length ? (
          responses.map((item, idx) => (
            <div key={`${item.time}-${idx}`} className="rounded bg-[#1f2937] px-2 py-1 text-xs">
              <p className="text-gray-400">{item.time ?? "-"}</p>
              <p className="text-yellow-300">
                {item.event ?? "EVENT"} → {item.action ?? "Action applied"}
              </p>
            </div>
          ))
        ) : (
          <p className="text-xs text-gray-500">No active auto responses yet.</p>
        )}
      </div>
    </div>
  );
}
