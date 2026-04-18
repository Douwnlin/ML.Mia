"use client";

import { formatCurrency } from "@/lib/format";

type AccountData = {
  total: number;
  base: number;
  gains: number;
};

export default function AccountPanel({
  data,
  fundsScope,
}: {
  data: AccountData;
  fundsScope: "home" | "simulation";
}) {
  const ledger =
    fundsScope === "home" ? "Live · Coinbase-linked" : "Simulation · paper funds";
  return (
    <div className="grid grid-cols-1 gap-4 rounded-2xl border border-gray-800 bg-[#121826] p-5 shadow-lg md:grid-cols-2">
      <div className="md:col-span-2">
        <p className="text-xs font-medium uppercase tracking-wide text-gray-500">{ledger}</p>
      </div>
      <div>
        <p className="text-sm text-gray-400">Invested Capital</p>
        <h2 className="text-lg">{formatCurrency(data.base)}</h2>
      </div>
      <div>
        <p className="text-sm text-gray-400">Locked Gains</p>
        <h2 className="text-lg text-green-400">{formatCurrency(data.gains)}</h2>
      </div>
    </div>
  );
}
