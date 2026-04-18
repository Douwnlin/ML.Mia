"use client";

type VolMap = Record<string, { value: number; adjustment: number; level: "LOW" | "MEDIUM" | "HIGH" }>;

function levelClass(level: "LOW" | "MEDIUM" | "HIGH"): string {
  if (level === "LOW") return "text-green-400";
  if (level === "MEDIUM") return "text-yellow-400";
  return "text-red-400";
}

export default function VolatilityPanel({ data }: { data: VolMap }) {
  const symbols = Object.keys(data || {});
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-3 font-semibold">Volatility</h2>
      <div className="space-y-1 text-sm">
        {symbols.length ? (
          symbols.map((symbol) => (
            <div key={symbol} className="flex items-center justify-between border-b border-gray-700 py-1">
              <span className="text-gray-200">{symbol}</span>
              <span className={levelClass(data[symbol].level)}>
                {data[symbol].level} (x{data[symbol].adjustment.toFixed(2)})
              </span>
            </div>
          ))
        ) : (
          <p className="text-gray-400">No volatility data yet.</p>
        )}
      </div>
    </div>
  );
}
