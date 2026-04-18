"use client";

import { useState } from "react";

import { apiClient } from "@/lib/apiClient";
import { formatCurrency } from "@/lib/format";

/** GET /decision — aligned with ensemble + last candle marker for `symbol`. */
export type LatestDecisionPayload = {
  scenario?: string;
  strategy?: string;
  confidence?: number;
  reasons?: string[];
  blocked_by?: string[];
  symbol?: string;
  ensemble_action?: string;
  final_signal?: number;
  disagreement?: boolean;
  candle_decision?: string;
  candle_timestamp?: number;
};

export type AccountData = {
  /** Stored execution mode: 1m | 5m | 15m | auto */
  timeframe?: string;
  /** Concrete candle TF when timeframe is auto (from bot). */
  effective_timeframe?: string;
  /** Multi-TF scanner rows (selected assets, max 5) from sim loop. */
  multi_tf_scanner?: Array<{
    asset: string;
    score: number;
    mode: string;
    weights: Record<string, number>;
    alignment: { up?: boolean; down?: boolean };
    hint_action?: string;
  }>;
  total: number;
  base: number;
  pnl_total?: number;
  gains: number;
  live_equity: number;
  peak_equity?: number;
  drawdown?: number;
  last_lock_amount: number;
  recovery_mode: "NORMAL" | "CAUTIOUS" | "DEFENSIVE" | "RECOVERY";
  recovery_drawdown: number;
  volatility_snapshot?: Record<string, { value: number; adjustment: number; level: "LOW" | "MEDIUM" | "HIGH" }>;
  correlation_snapshot?: { symbols: string[]; values: Record<string, Record<string, number>> };
  risk_warning?: string;
  cooldown_snapshot?: { active: boolean; remaining_sec: number; reason: string; loss_streak: number };
  execution_snapshot?: { mode: string; slippage_bps: number; fill_ratio: number; note: string };
  execution_mode?: "SIM" | "SANDBOX" | "LIVE";
  execution_daily_count?: number;
  execution_daily_date?: string;
  exchange_sync_snapshot?: { ok?: boolean; timestamp?: string; positions_count?: number; balance_keys?: string[] };
  failsafe_snapshot?: { errors: number; status: "RUNNING" | "STOPPED"; reason: string };
  runtime_config?: { size_multiplier?: number; confidence_threshold?: number; cooldown?: number; trading_enabled?: boolean };
  auto_response_snapshot?: {
    active_responses?: Array<{ time?: string; event?: string; action?: string; scenario?: string; learning_source?: string }>;
    last_applied?: { action?: string; scenario?: string; learning_source?: string };
    scenario?: string;
    best_responses?: Record<string, { action?: string; score?: number }>;
    meta_learning?: {
      scenario?: string;
      selected_strategy?: string;
      strategies?: Array<{ strategy: string; score: number; avg: number; trades: number }>;
      min_samples?: number;
    };
    meta_allocation?: {
      scenario?: string;
      symbol?: string;
      allocations?: Record<string, number>;
    };
    ensemble?: {
      scenario?: string;
      final_signal?: number;
      confidence?: number;
      action?: string;
      disagreement?: boolean;
      thresholds?: { buy_threshold?: number; sell_threshold?: number; disagreement_threshold?: number };
      calibration?: { window?: number; samples?: number; hit_rate?: number; thresholds?: { buy_threshold?: number; sell_threshold?: number; disagreement_threshold?: number } };
      signals?: Array<{ strategy: string; signal: number; confidence: number; weight: number }>;
    };
  };
  system_status?: "RUNNING" | "STOPPED";
  shutdown_reason?: string;
  profit_locks: Array<{ threshold: number; ratio: number; triggered: boolean }>;
  logs: Array<{ type: string; amount: number; timestamp: string }>;
  funds_scope?: string;
};

type WithdrawSource = "capital" | "gains";

function formatMoney(n: number) {
  return formatCurrency(n);
}

export default function FundControls({
  account,
  fundsScope,
  onUpdated,
}: {
  account?: AccountData | null;
  fundsScope: "home" | "simulation";
  onUpdated: (data: AccountData) => void;
}) {
  const [amount, setAmount] = useState("");
  const [status, setStatus] = useState("");
  const [withdrawSource, setWithdrawSource] = useState<WithdrawSource>("gains");

  const capitalAvailable = account ? Math.min(account.live_equity, account.base) : null;
  const gainsAvailable = account?.gains;

  const submitDeposit = async () => {
    const value = Number(amount);
    if (!Number.isFinite(value) || value <= 0) {
      setStatus("Enter a valid amount");
      return;
    }
    try {
      const res = await apiClient.post<AccountData>("/deposit", { amount: value, scope: fundsScope });
      onUpdated(res.data);
      setStatus("Deposit complete (invested capital)");
      setAmount("");
    } catch (error: any) {
      setStatus(error?.response?.data?.detail || "Deposit failed");
    }
  };

  const submitWithdraw = async () => {
    const value = Number(amount);
    if (!Number.isFinite(value) || value <= 0) {
      setStatus("Enter a valid amount");
      return;
    }
    try {
      const res = await apiClient.post<AccountData>("/withdraw", {
        amount: value,
        source: withdrawSource === "capital" ? "capital" : "gains",
        scope: fundsScope,
      });
      onUpdated(res.data);
      setStatus(withdrawSource === "capital" ? "Withdrawal from invested capital complete" : "Withdrawal from locked gains complete");
      setAmount("");
    } catch (error: any) {
      setStatus(error?.response?.data?.detail || "Withdraw failed");
    }
  };

  const ledgerTitle = fundsScope === "home" ? "Funds · Home (live)" : "Funds · Simulation (paper)";

  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-1 font-semibold">{ledgerTitle}</h2>
      <p className="mb-3 text-xs text-gray-500">
        {fundsScope === "home"
          ? "Deposits and withdrawals apply to your Home balance (Coinbase path when live trading)."
          : "Deposits and withdrawals apply only to the paper simulation ledger."}
      </p>
      <input
        type="number"
        value={amount}
        placeholder="Amount"
        className="mb-2 w-full rounded bg-[#0B0F1A] p-2 text-white outline-none"
        onChange={(e) => setAmount(e.target.value)}
      />
      <p className="mb-3 text-xs text-gray-500">Deposits go to invested capital only.</p>

      <p className="mb-1.5 text-xs font-medium text-gray-400">Withdraw from</p>
      <div className="mb-2 flex rounded-lg border border-gray-700 bg-[#0B0F1A] p-0.5">
        <button
          type="button"
          onClick={() => setWithdrawSource("capital")}
          className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium transition-all duration-150 ease-out will-change-transform touch-manipulation active:scale-[0.98] active:brightness-95 ${
            withdrawSource === "capital" ? "bg-gray-700 text-white" : "text-gray-400 hover:text-gray-200"
          }`}
        >
          Invested capital
        </button>
        <button
          type="button"
          onClick={() => setWithdrawSource("gains")}
          className={`flex-1 rounded-md px-2 py-1.5 text-xs font-medium transition-all duration-150 ease-out will-change-transform touch-manipulation active:scale-[0.98] active:brightness-95 ${
            withdrawSource === "gains" ? "bg-gray-700 text-white" : "text-gray-400 hover:text-gray-200"
          }`}
        >
          Locked gains
        </button>
      </div>
      <p className="mb-3 text-xs text-gray-500">
        {withdrawSource === "capital" ? (
          <>
            Available (capital):{" "}
            <span className="text-gray-300">{capitalAvailable !== null ? formatMoney(capitalAvailable) : "—"}</span>
          </>
        ) : (
          <>
            Available (locked gains):{" "}
            <span className="text-gray-300">{gainsAvailable !== undefined ? formatMoney(gainsAvailable) : "—"}</span>
          </>
        )}
      </p>

      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => void submitDeposit()}
          className="flex-1 select-none rounded bg-green-600 p-2 text-sm transition-[transform,filter] duration-150 ease-out will-change-transform touch-manipulation active:scale-[0.96] active:brightness-90"
        >
          Deposit
        </button>
        <button
          type="button"
          onClick={() => void submitWithdraw()}
          className="flex-1 select-none rounded bg-red-600 p-2 text-sm transition-[transform,filter] duration-150 ease-out will-change-transform touch-manipulation active:scale-[0.96] active:brightness-90"
        >
          Withdraw
        </button>
      </div>
      <p className="mt-2 text-xs text-gray-400">{status}</p>
    </div>
  );
}
