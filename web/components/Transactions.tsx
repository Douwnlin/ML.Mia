"use client";

import { formatCurrency } from "@/lib/format";

type TxRow = {
  type: string;
  amount: number;
  timestamp: string;
};

export default function Transactions({ logs }: { logs: TxRow[] }) {
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-3 font-semibold">Transactions</h2>
      <div className="max-h-56 space-y-1 overflow-y-auto">
        {logs.length ? (
          logs.map((tx, idx) => (
            <div key={`${tx.timestamp}-${idx}`} className="flex justify-between border-b border-gray-700 py-1 text-sm">
              <span className="text-gray-300">{tx.type}</span>
              <span className={tx.type === "deposit" ? "text-green-400" : "text-red-400"}>
                {formatCurrency(tx.amount)}
              </span>
            </div>
          ))
        ) : (
          <p className="text-sm text-gray-400">No transactions yet.</p>
        )}
      </div>
    </div>
  );
}
