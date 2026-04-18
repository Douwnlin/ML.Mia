"use client";

import { formatSignedCurrency } from "@/lib/format";

type ProfitLockLevel = {
  threshold: number;
  ratio: number;
  triggered: boolean;
};

export default function ProfitLockPanel({
  levels,
  lastLockAmount,
}: {
  levels: ProfitLockLevel[];
  lastLockAmount: number;
}) {
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-2 font-semibold">Profit Locks</h2>
      <div className="space-y-1 text-sm text-gray-300">
        {levels.map((level) => (
          <p key={`${level.threshold}-${level.ratio}`}>
            {Math.round(level.threshold * 100)}% {"->"} {Math.round(level.ratio * 100)}% locked{" "}
            {level.triggered ? "✅" : "⏳"}
          </p>
        ))}
      </div>
      <p className="mt-3 text-sm text-green-400">
        {lastLockAmount > 0 ? `${formatSignedCurrency(lastLockAmount)} secured from last milestone` : "No lock triggered yet"}
      </p>
    </div>
  );
}
