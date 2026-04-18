"use client";

import type { AccountData } from "@/components/FundControls";

export default function StrategyAllocationWidget({ account }: { account: AccountData | null }) {
  const allocation = ((account?.auto_response_snapshot as any)?.meta_allocation || {}) as {
    scenario?: string;
    allocations?: Record<string, number>;
  };
  const entries = Object.entries(allocation.allocations || {}).sort((a, b) => Number(b[1]) - Number(a[1]));

  return (
    <div className="space-y-2 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="text-sm text-gray-300">Strategy Allocation</p>
      <p className="text-xs text-gray-400">Regime: {allocation.scenario || "UNKNOWN"}</p>
      <div className="space-y-2">
        {entries.length ? (
          entries.map(([name, value]) => {
            const pct = Math.max(0, Math.min(100, Number(value) * 100));
            return (
              <div key={name} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-gray-300">{name}</span>
                  <span className="text-cyan-300">{pct.toFixed(1)}%</span>
                </div>
                <div className="h-2 w-full rounded bg-[#0B0F1A]">
                  <div className="h-2 rounded bg-cyan-500" style={{ width: `${pct}%` }} />
                </div>
              </div>
            );
          })
        ) : (
          <p className="text-xs text-gray-500">Allocations unavailable yet.</p>
        )}
      </div>
    </div>
  );
}
