"use client";

export default function CapitalFlow({ total, base, gains }: { total: number; base: number; gains: number }) {
  const safeTotal = Math.max(total, 0.0001);
  const investedPct = Math.max(0, Math.min(100, (base / safeTotal) * 100));
  const gainsPct = Math.max(0, Math.min(100, (gains / safeTotal) * 100));

  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <p className="mb-2 text-sm text-gray-400">Capital Flow</p>
      <div className="flex items-center gap-2">
        <div className="h-3 rounded bg-blue-500" style={{ width: `${investedPct}%` }} />
        <div className="h-3 rounded bg-green-500" style={{ width: `${gainsPct}%` }} />
      </div>
      <div className="mt-2 flex justify-between text-xs text-gray-400">
        <span>Invested</span>
        <span>Gains</span>
      </div>
    </div>
  );
}
