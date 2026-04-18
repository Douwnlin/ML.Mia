"use client";

import { useEffect, useState } from "react";

import { apiClient } from "@/lib/apiClient";
import { formatCryptoSize, formatCurrency, formatSignedCurrency } from "@/lib/format";

export type AuditTradeRow = {
  timestamp: string;
  symbol: string;
  action: string;
  size: number;
  price: number;
  value: number;
  pnl: number;
  entry_value?: number;
  scenario?: string | null;
  strategy?: string | null;
};

type Props = {
  /** From GET /sim/portfolio or WebSocket — preferred. */
  trades?: AuditTradeRow[] | null;
};

function parseTs(raw: string): number {
  const n = Date.parse(raw);
  return Number.isNaN(n) ? 0 : n;
}

export default function TradeAuditLog({ trades: tradesProp }: Props) {
  const [trades, setTrades] = useState<AuditTradeRow[]>(tradesProp ?? []);

  useEffect(() => {
    if (tradesProp?.length) {
      setTrades(tradesProp);
    }
  }, [tradesProp]);

  useEffect(() => {
    async function loadTrades() {
      try {
        const res = await apiClient.get<{ trades?: AuditTradeRow[] }>("/sim/audit-trades", {
          params: { limit: 500 },
        });
        const next = res.data?.trades ?? [];
        setTrades(next);
      } catch {
        // keep prior
      }
    }
    void loadTrades();
    const interval = setInterval(() => void loadTrades(), 2000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-3 font-semibold text-white">Trade log</h2>
      <div className="mia-inset-scroll max-h-64 overflow-x-auto overflow-y-auto text-xs">
        <div className="mb-1 grid min-w-[640px] grid-cols-[88px_1fr_52px_72px_72px_72px_64px] gap-2 border-b border-gray-700 pb-1 font-medium text-gray-500">
          <span>Time</span>
          <span>Symbol</span>
          <span>Side</span>
          <span className="text-right">Size</span>
          <span className="text-right">Price</span>
          <span className="text-right">Value</span>
          <span className="text-right">PnL</span>
        </div>
        <div className="space-y-1">
          {trades.length ? (
            trades.map((t, i) => {
              const side = String(t.action || "").toUpperCase();
              const isBuy = side === "BUY";
              return (
                <div
                  key={`${t.timestamp}-${i}`}
                  className="grid min-w-[640px] grid-cols-[88px_1fr_52px_72px_72px_72px_64px] gap-2 border-b border-gray-800/80 py-1 text-gray-200"
                >
                  <span className="text-gray-400">
                    {parseTs(String(t.timestamp))
                      ? new Date(parseTs(String(t.timestamp))).toLocaleTimeString()
                      : "—"}
                  </span>
                  <span className="font-mono">{t.symbol}</span>
                  <span className={isBuy ? "text-emerald-400" : "text-rose-400"}>{side || "—"}</span>
                  <span className="text-right font-mono">{formatCryptoSize(Number(t.size))}</span>
                  <span className="text-right font-mono">{formatCurrency(Number(t.price))}</span>
                  <span className="text-right font-mono">{formatCurrency(Number(t.value))}</span>
                  <span
                    className={`text-right font-mono ${
                      Number(t.pnl) > 0 ? "text-emerald-400" : Number(t.pnl) < 0 ? "text-rose-400" : "text-gray-400"
                    }`}
                  >
                    {formatSignedCurrency(Number(t.pnl))}
                  </span>
                </div>
              );
            })
          ) : (
            <p className="text-sm text-gray-500">No legs recorded yet (open + close positions to populate).</p>
          )}
        </div>
      </div>
    </div>
  );
}
