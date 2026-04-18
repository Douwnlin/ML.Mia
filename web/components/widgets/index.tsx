"use client";

import { CandlestickData } from "lightweight-charts";
import React, { useCallback, useRef, useState } from "react";

import { apiClient } from "@/lib/apiClient";

import AccountPanel from "@/components/AccountPanel";
import AlertRules from "@/components/AlertRules";
import AutoResponseWidget from "@/components/AutoResponseWidget";
import CapitalChart from "@/components/CapitalChart";
import Chart from "@/components/Chart";
import CorrelationPanel from "@/components/CorrelationPanel";
import CoreRuntimeWidget from "@/components/CoreRuntimeWidget";
import ControlWidget from "@/components/ControlWidget";
import RemoteWidget from "@/components/RemoteWidget";
import DisciplinePanel from "@/components/DisciplinePanel";
import AlertCenter from "@/components/AlertCenter";
import LogsWidget from "@/components/LogsWidget";
import MetricCard from "@/components/MetricCard";
import PerformanceStatusPanel from "@/components/PerformanceStatusPanel";
import StrategyAllocationWidget from "@/components/StrategyAllocationWidget";
import StrategyEnsembleWidget from "@/components/StrategyEnsembleWidget";
import StrategyIntelligenceWidget from "@/components/StrategyIntelligenceWidget";
import SystemHealthPanel from "@/components/SystemHealthPanel";
import TradeAuditLog, { type AuditTradeRow } from "@/components/TradeAuditLog";
import Transactions from "@/components/Transactions";
import VolatilityPanel from "@/components/VolatilityPanel";
import AssetSelector from "@/components/AssetSelector";
import FundControls from "@/components/FundControls";
import TimeframeSelector from "@/components/TimeframeSelector";
import type { AccountData, LatestDecisionPayload } from "@/components/FundControls";
import type { ExecutionTimeframe } from "@/lib/executionTimeframe";
import { formatCurrency, formatSignedCurrency } from "@/lib/format";

export type PortfolioData = {
  equity: number[];
  trades: Array<{ pnl?: number }>;
  pnl: number;
  /** Closed sim round-trips (DB rows). */
  closed_trade_count?: number;
  /** Open sim positions (from sim loop snapshot). */
  open_position_count?: number;
  realized_pnl?: number;
  unrealized_pnl?: number;
  /** Free cash vs open notional (sim ledger). */
  cash?: number;
  invested?: number;
  gain_pot?: number;
  /** Terminal-style BUY/SELL legs — latest first. */
  audit_trades?: AuditTradeRow[];
  /** Open sim positions (from GET /sim/portfolio); includes ML exit advisory when enabled. */
  open_positions?: SimOpenPositionRow[];
};

export type SimOpenPositionRow = {
  symbol?: string;
  unrealized_pnl?: number;
  mark_price?: number;
  entry?: number;
  ml_exit?: {
    action?: string;
    confidence?: number;
    score?: number;
    source?: string;
  };
};

export type TradeMarker = {
  timestamp: number;
  price: number;
  side: "buy" | "sell";
  pnl: number;
};

/** Ensemble output at candle close (from GET /chart/decisions). */
export type DecisionMarker = {
  timestamp: number;
  price: number;
  decision: "buy" | "sell" | "hold";
};

export type FundsScope = "home" | "simulation";

export type WidgetContext = {
  data: PortfolioData | null;
  candles: CandlestickData[];
  markers: TradeMarker[];
  /** Per-candle ensemble decision markers (buy / sell / hold). */
  decisionMarkers: DecisionMarker[];
  livePrice: number | null;
  account: AccountData | null;
  isSim: boolean;
  /** Which ledger the Funds widget and account balances use (separate Home vs Simulation balances). */
  fundsScope: FundsScope;
  /** Active Coinbase / ccxt pair (BTC-USD) — candles & price poll; must be one of selectedAssets. */
  chartSymbol: string;
  /** Which symbols the bot persists (max 5); POST /set-asset `{ assets }`. */
  selectedAssets: string[];
  /** Updates portfolio symbols and syncs backend; may adjust chart if the active chart was removed. */
  onSelectedAssetsChange: (assets: string[]) => void;
  /** Chart focus only (local + cache); does not replace the multi-asset list. */
  onChartSymbolChange: (symbol: string) => void;
  /** Candle interval for chart + backend sim execution (POST /timeframe). */
  chartTimeframe: ExecutionTimeframe;
  /** When chartTimeframe is *auto*, concrete TF from bot (GET /account effective_timeframe). */
  effectiveExecutionTimeframe?: string | null;
  onChartTimeframeChange: (tf: ExecutionTimeframe) => void;
  /** Called after deposit/withdraw so the dashboard reflects new balances. */
  onAccountUpdated?: (data: AccountData) => void;
  /** GET /decision (and WebSocket `decision` on home) — ensemble-aligned explainer. */
  latestDecision: LatestDecisionPayload | null;
};

export type WidgetType =
  | "chart"
  | "account"
  | "control"
  | "remote"
  | "brain"
  | "capital"
  | "pnl"
  | "trade_log"
  | "logs"
  | "alerts"
  | "alert_center"
  | "alert_rules"
  | "performance_status"
  | "strategy_intelligence"
  | "strategy_allocation"
  | "strategy_ensemble"
  | "auto_response"
  | "funds"
  | "asset_selector"
  | "multi_tf_scanner"
  | "core_runtime";

type WidgetDef = {
  name: string;
  w: number;
  h: number;
  minW: number;
  minH: number;
  render: (ctx: WidgetContext) => React.ReactNode;
};

function BrainPanel({
  account,
  latestDecision,
}: {
  account: AccountData | null;
  latestDecision: LatestDecisionPayload | null;
}) {
  return (
    <div className="space-y-2 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="text-sm text-gray-400">Brain / Risk State</p>
      <p className="text-green-400">Recovery: {account?.recovery_mode ?? "NORMAL"}</p>
      <p className="text-xs text-gray-400">
        Drawdown: {(Math.abs(Number(account?.drawdown ?? 0)) * 100).toFixed(2)}%
      </p>
      <p className="text-xs text-gray-400">Execution: {account?.execution_mode ?? "SIM"}</p>
      {latestDecision ? (
        <div className="mt-2 border-t border-gray-800 pt-2">
          <p className="text-[11px] font-medium text-gray-500">Trade decision (ensemble + candle)</p>
          <p className="text-xs text-cyan-300">
            {latestDecision.ensemble_action ?? "—"} · signal {Number(latestDecision.final_signal ?? 0).toFixed(2)}
            {latestDecision.disagreement ? (
              <span className="text-yellow-400"> · disagreement</span>
            ) : null}
          </p>
          <p className="text-xs text-gray-300">
            Candle: {latestDecision.candle_decision ?? "—"} · Strategy: {latestDecision.strategy ?? "—"} ·{" "}
            {latestDecision.scenario ?? "—"}
          </p>
          {latestDecision.reasons?.length ? (
            <ul className="list-disc pl-4 text-[11px] text-gray-400">
              {latestDecision.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          ) : null}
          {latestDecision.blocked_by?.length ? (
            <p className="text-xs text-yellow-500">Blocked: {latestDecision.blocked_by.join(", ")}</p>
          ) : null}
        </div>
      ) : (
        <p className="text-xs text-gray-500">No decision payload yet — start sim or wait for refresh.</p>
      )}
    </div>
  );
}

function MultiTFScannerPanel({ account }: { account: AccountData | null }) {
  const rows = account?.multi_tf_scanner ?? [];
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="mb-1 text-sm font-medium text-gray-200">Multi-TF intelligence</p>
      <p className="mb-3 text-xs text-gray-500">
        1m / 5m / 15m features, adaptive weights, ~45s cache — portfolio symbols only (max 5).
      </p>
      {!rows.length ? (
        <p className="text-xs text-gray-500">Start the sim loop to populate this panel.</p>
      ) : (
        <div className="mia-inset-scroll max-h-56 space-y-2 overflow-y-auto">
          {rows.map((row) => (
            <div key={row.asset} className="rounded border border-gray-800/80 bg-[#0B0F1A] p-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-gray-100">{row.asset}</span>
                <span className="shrink-0 rounded bg-violet-950/60 px-1.5 py-0.5 text-violet-200">{row.mode}</span>
              </div>
              <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-gray-400">
                <span>
                  score <span className="text-emerald-400/90">{Number(row.score).toFixed(3)}</span>
                </span>
                <span>
                  hint <span className="text-gray-200">{row.hint_action ?? "—"}</span>
                </span>
              </div>
              <div className="mt-1 font-mono text-[10px] text-gray-500">
                w 1m={row.weights?.tf1m != null ? row.weights.tf1m.toFixed(2) : "—"} 5m=
                {row.weights?.tf5m != null ? row.weights.tf5m.toFixed(2) : "—"} 15m=
                {row.weights?.tf15m != null ? row.weights.tf15m.toFixed(2) : "—"}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AlertsPanel({
  account,
  fundsScope,
  onAccountUpdated,
}: {
  account: AccountData | null;
  fundsScope: FundsScope;
  onAccountUpdated?: (data: AccountData) => void;
}) {
  const [clearing, setClearing] = useState(false);
  const clearingRef = useRef(false);
  const warnings: string[] = [];
  if (account?.risk_warning) {
    warnings.push(account.risk_warning);
  }
  if (account?.shutdown_reason) {
    warnings.push(account.shutdown_reason);
  }
  const errCount = Number(account?.failsafe_snapshot?.errors ?? 0);
  const handleClearErrors = useCallback(async () => {
    if (clearingRef.current) {
      return;
    }
    clearingRef.current = true;
    setClearing(true);
    try {
      const postRes = await apiClient.post<{
        ok?: boolean;
        failsafe_snapshot?: { errors?: number; status?: string; reason?: string };
      }>("/account/clear-failsafe-errors", {});
      const getRes = await apiClient.get<AccountData>("/account", { params: { scope: fundsScope } });
      const base = getRes.data;
      const rawFs = postRes.data?.failsafe_snapshot;
      const failsafe_snapshot: AccountData["failsafe_snapshot"] = rawFs
        ? {
            errors: Number(rawFs.errors ?? 0),
            status: rawFs.status === "STOPPED" ? "STOPPED" : "RUNNING",
            reason: String(rawFs.reason ?? ""),
          }
        : base.failsafe_snapshot;
      onAccountUpdated?.({
        ...base,
        failsafe_snapshot,
      });
    } catch {
      // network / API — keep prior account snapshot
    } finally {
      clearingRef.current = false;
      setClearing(false);
    }
  }, [fundsScope, onAccountUpdated]);

  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-3">
      <div className="mb-2 flex items-start justify-between gap-2">
        <p className="text-sm text-gray-400">Alerts</p>
        <button
          type="button"
          disabled={clearing || errCount <= 0}
          onClick={() => void handleClearErrors()}
          className="shrink-0 rounded border border-gray-600 bg-[#0B0F1A] px-2 py-1 text-xs text-gray-200 hover:border-gray-500 hover:bg-gray-800/80 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {clearing ? "Clearing…" : "Clear errors"}
        </button>
      </div>
      {warnings.length ? (
        warnings.map((w) => (
          <p key={w} className="mb-1 text-sm text-yellow-400">
            {w}
          </p>
        ))
      ) : (
        <p className="text-sm text-gray-400">No active alerts.</p>
      )}
      <SystemHealthPanel status={account?.system_status} failsafe={account?.failsafe_snapshot} />
    </div>
  );
}

export const WIDGETS: Record<WidgetType, WidgetDef> = {
  chart: {
    name: "Chart",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: (ctx) => (
      <div className="flex h-full min-h-0 flex-col gap-2">
        <TimeframeSelector
          value={ctx.chartTimeframe}
          onChange={ctx.onChartTimeframeChange}
          effectiveTimeframe={ctx.effectiveExecutionTimeframe}
        />
        <div className="min-h-[220px] flex-1">
          <Chart
            data={ctx.candles}
            livePrice={ctx.livePrice}
            symbol={ctx.chartSymbol}
            trades={ctx.markers}
            decisions={ctx.decisionMarkers}
          />
        </div>
      </div>
    ),
  },
  asset_selector: {
    name: "Asset selector",
    w: 3,
    h: 3,
    minW: 3,
    minH: 3,
    render: (ctx) => (
      <AssetSelector
        chartSymbol={ctx.chartSymbol}
        selectedAssets={ctx.selectedAssets}
        onSelectedAssetsChange={ctx.onSelectedAssetsChange}
        onChartSymbolChange={ctx.onChartSymbolChange}
      />
    ),
  },
  multi_tf_scanner: {
    name: "Multi-TF scanner",
    w: 3,
    h: 3,
    minW: 3,
    minH: 3,
    render: (ctx) => <MultiTFScannerPanel account={ctx.account} />,
  },
  account: {
    name: "Account",
    w: 3,
    h: 2,
    minW: 3,
    minH: 2,
    render: (ctx) => (
      <AccountPanel
        data={ctx.account ?? { total: 0, base: 0, gains: 0 }}
        fundsScope={ctx.fundsScope}
      />
    ),
  },
  funds: {
    name: "Funds",
    w: 3,
    h: 3,
    minW: 3,
    minH: 3,
    render: (ctx) => (
      <FundControls
        account={ctx.account}
        fundsScope={ctx.fundsScope}
        onUpdated={(data) => {
          ctx.onAccountUpdated?.(data);
        }}
      />
    ),
  },
  control: {
    name: "Control panel",
    w: 4,
    h: 5,
    minW: 3,
    minH: 4,
    render: (ctx) => <ControlWidget scope={ctx.isSim ? "simulation" : "live"} />,
  },
  remote: {
    name: "Remote",
    w: 3,
    h: 4,
    minW: 3,
    minH: 3,
    render: (ctx) => <RemoteWidget scope={ctx.isSim ? "simulation" : "live"} />,
  },
  brain: {
    name: "Brain Panel",
    w: 3,
    h: 3,
    minW: 3,
    minH: 3,
    render: (ctx) => <BrainPanel account={ctx.account} latestDecision={ctx.latestDecision} />,
  },
  capital: {
    name: "Capital Chart",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: (ctx) => <CapitalChart fundsScope={ctx.fundsScope} />,
  },
  pnl: {
    name: "PnL Tracker",
    w: 3,
    h: 2,
    minW: 3,
    minH: 2,
    render: (ctx) => {
      const closed = ctx.data?.closed_trade_count ?? ctx.data?.trades?.length ?? 0;
      const open = ctx.data?.open_position_count ?? 0;
      const ur = ctx.data?.unrealized_pnl;
      const simActivity = ctx.isSim ? `${closed} closed · ${open} open` : `${ctx.data?.trades?.length ?? 0}`;
      const openRows = ctx.isSim ? ctx.data?.open_positions ?? [] : [];
      const mlLine = (() => {
        if (!openRows.length) {
          return null;
        }
        const r = openRows[0];
        const sym = String(r.symbol ?? "?");
        const ml = r.ml_exit;
        if (!ml || typeof ml.action !== "string") {
          return `${sym} · ML: —`;
        }
        const conf =
          typeof ml.confidence === "number" && Number.isFinite(ml.confidence)
            ? ml.confidence.toFixed(2)
            : "—";
        const act = ml.action;
        const src =
          ml.source === "dqn"
            ? "DQN"
            : ml.source === "q_rl"
              ? "Q"
              : ml.source === "logistic"
                ? "logit"
                : "";
        const tag = src ? `${src} · ` : "";
        if (act === "EXIT") {
          return `${sym} · ${tag}ML: EXIT NOW ⚠ (${conf})`;
        }
        return `${sym} · ${tag}ML: ${act} (${conf})`;
      })();
      return (
        <div className="space-y-2">
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            <MetricCard
              title={ctx.isSim ? "Sim Equity" : "Equity"}
              value={formatCurrency(Number(ctx.data?.equity?.slice(-1)[0] ?? 0))}
            />
            <MetricCard
              title={ctx.isSim ? "Sim PnL (realized + unreal.)" : "PnL"}
              value={formatSignedCurrency(Number(ctx.data?.pnl ?? 0))}
              colorClass={(ctx.data?.pnl ?? 0) >= 0 ? "text-profit" : "text-loss"}
            />
            <MetricCard
              title={ctx.isSim ? "Sim activity" : "Trades"}
              value={simActivity}
              subtitle={
                ctx.isSim && open > 0 && ur !== undefined ? `Unrealized ${formatSignedCurrency(ur)}` : undefined
              }
            />
          </div>
          {ctx.isSim && openRows.length > 0 && mlLine ? (
            <p className="rounded-md border border-white/10 bg-white/5 px-3 py-2 text-xs text-zinc-300">
              Position: {mlLine}
            </p>
          ) : null}
        </div>
      );
    },
  },
  trade_log: {
    name: "Trade Log",
    w: 3,
    h: 3,
    minW: 3,
    minH: 3,
    render: (ctx) =>
      ctx.isSim ? (
        <TradeAuditLog trades={ctx.data?.audit_trades ?? undefined} />
      ) : (
        <Transactions logs={ctx.account?.logs ?? []} />
      ),
  },
  logs: {
    name: "Execution Logs",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: () => <LogsWidget />,
  },
  alert_center: {
    name: "Alert Center",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: () => <AlertCenter />,
  },
  alert_rules: {
    name: "Alert Rules",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: () => <AlertRules />,
  },
  performance_status: {
    name: "Performance Status",
    w: 3,
    h: 2,
    minW: 3,
    minH: 2,
    render: (ctx) => <PerformanceStatusPanel account={ctx.account} />,
  },
  core_runtime: {
    name: "Core runtime health",
    w: 4,
    h: 4,
    minW: 3,
    minH: 3,
    render: () => <CoreRuntimeWidget />,
  },
  auto_response: {
    name: "Auto Response",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: (ctx) => <AutoResponseWidget account={ctx.account} />,
  },
  strategy_intelligence: {
    name: "Strategy Intelligence",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: (ctx) => <StrategyIntelligenceWidget account={ctx.account} />,
  },
  strategy_allocation: {
    name: "Strategy Allocation",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: (ctx) => <StrategyAllocationWidget account={ctx.account} />,
  },
  strategy_ensemble: {
    name: "Strategy Ensemble",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: (ctx) => <StrategyEnsembleWidget account={ctx.account} />,
  },
  alerts: {
    name: "Risk Alerts",
    w: 4,
    h: 3,
    minW: 4,
    minH: 3,
    render: (ctx) => (
      <div className="space-y-3">
        <AlertsPanel
          account={ctx.account}
          fundsScope={ctx.fundsScope}
          onAccountUpdated={ctx.onAccountUpdated}
        />
        <DisciplinePanel cooldown={ctx.account?.cooldown_snapshot} execution={ctx.account?.execution_snapshot} />
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <VolatilityPanel data={ctx.account?.volatility_snapshot ?? {}} />
          <CorrelationPanel snapshot={ctx.account?.correlation_snapshot} warning={ctx.account?.risk_warning} />
        </div>
      </div>
    ),
  },
};
