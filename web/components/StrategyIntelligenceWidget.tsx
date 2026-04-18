"use client";

import type { AccountData } from "@/components/FundControls";

type StrategyRow = {
  strategy: string;
  score: number;
  avg: number;
  trades: number;
};

export default function StrategyIntelligenceWidget({ account }: { account: AccountData | null }) {
  const meta = ((account?.auto_response_snapshot as any)?.meta_learning || {}) as {
    scenario?: string;
    selected_strategy?: string;
    strategies?: StrategyRow[];
    min_samples?: number;
  };
  const rows = Array.isArray(meta.strategies) ? meta.strategies : [];

  return (
    <div className="space-y-2 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="text-sm text-gray-300">Strategy Intelligence</p>
      <p className="text-xs text-gray-400">Current Regime: {meta.scenario || "UNKNOWN"}</p>
      <p className="text-xs text-cyan-300">Selected Strategy: {meta.selected_strategy || "TREND"}</p>
      <p className="text-[11px] text-gray-500">Min samples: {Number(meta.min_samples ?? 5)}</p>
      <div className="max-h-40 space-y-1 overflow-y-auto">
        {rows.length ? (
          rows.map((row) => (
            <div key={row.strategy} className="rounded bg-[#1f2937] px-2 py-1 text-xs">
              <p className={`${row.strategy === meta.selected_strategy ? "text-green-400" : "text-gray-300"}`}>
                {row.strategy}
              </p>
              <p className="text-gray-400">
                Avg: {Number(row.avg).toFixed(2)} | Score: {Number(row.score).toFixed(3)} | Trades: {Number(row.trades)}
              </p>
            </div>
          ))
        ) : (
          <p className="text-xs text-gray-500">Learning in progress. Need more completed trades.</p>
        )}
      </div>
    </div>
  );
}
