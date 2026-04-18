"use client";

import type { AccountData } from "@/components/FundControls";
import { formatCurrency } from "@/lib/format";

export default function PerformanceStatusPanel({ account }: { account: AccountData | null }) {
  const pnl = Number(account?.pnl_total ?? 0);
  // Session drawdown from DrawdownManager is a positive fraction below peak; withdrawals are neutralized server-side.
  const ddFrac = Math.abs(Number(account?.drawdown ?? 0));
  const drawdownPct = ddFrac * 100;
  const status = drawdownPct >= 20 ? "CRITICAL" : drawdownPct >= 10 ? "WARNING" : "NORMAL";
  const statusClass = status === "CRITICAL" ? "text-red-400" : status === "WARNING" ? "text-yellow-400" : "text-green-400";

  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="mb-1 text-sm text-gray-400">Performance Status</p>
      <p className="text-sm text-gray-300">PnL Today: {formatCurrency(pnl)}</p>
      <p className="text-sm text-gray-300">Drawdown: {drawdownPct.toFixed(2)}%</p>
      <p className={`text-sm ${statusClass}`}>Status: {status}</p>
    </div>
  );
}
