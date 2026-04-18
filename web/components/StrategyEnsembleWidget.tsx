"use client";

import type { AccountData } from "@/components/FundControls";

type EnsembleSignal = {
  strategy: string;
  signal: number;
  confidence: number;
  weight: number;
};

export default function StrategyEnsembleWidget({ account }: { account: AccountData | null }) {
  const ensemble = ((account?.auto_response_snapshot as any)?.ensemble || {}) as {
    scenario?: string;
    final_signal?: number;
    confidence?: number;
    action?: string;
    disagreement?: boolean;
    thresholds?: { buy_threshold?: number; sell_threshold?: number; disagreement_threshold?: number };
    calibration?: { window?: number; samples?: number; hit_rate?: number; thresholds?: { buy_threshold?: number; sell_threshold?: number; disagreement_threshold?: number } };
    signals?: EnsembleSignal[];
  };
  const calibration = ensemble.calibration || {};
  const thresholds = ensemble.thresholds || calibration.thresholds || {};
  const votes = Array.isArray(ensemble.signals) ? ensemble.signals : [];
  const finalSignal = Number(ensemble.final_signal ?? 0);
  const barPct = Math.max(0, Math.min(100, Math.abs(finalSignal) * 100));

  return (
    <div className="space-y-2 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="text-sm text-gray-300">Strategy Ensemble</p>
      <p className="text-xs text-gray-400">Regime: {ensemble.scenario || "UNKNOWN"}</p>
      <div className="space-y-1 rounded bg-[#1f2937] px-2 py-1">
        {votes.length ? (
          votes.map((v) => (
            <p key={v.strategy} className="text-xs text-gray-300">
              {v.strategy}: {Number(v.signal).toFixed(2)} (c {Number(v.confidence).toFixed(2)} / w {Number(v.weight).toFixed(2)})
            </p>
          ))
        ) : (
          <p className="text-xs text-gray-500">No strategy votes yet.</p>
        )}
      </div>
      <p className="text-xs text-cyan-300">
        Final Signal: {finalSignal >= 0 ? "+" : ""}
        {finalSignal.toFixed(2)} {"->"} {ensemble.action || "WAIT"}
      </p>
      <p className="text-[11px] text-gray-400">
        Thr B/S/D: {Number(thresholds.buy_threshold ?? 0.2).toFixed(2)} / {Number(thresholds.sell_threshold ?? -0.2).toFixed(2)} /{" "}
        {Number(thresholds.disagreement_threshold ?? 1.5).toFixed(2)}
      </p>
      <p className="text-[11px] text-gray-500">
        Hit-rate: {(Number(calibration.hit_rate ?? 0) * 100).toFixed(1)}% ({Number(calibration.samples ?? 0)} samples)
      </p>
      <div className="h-2 w-full rounded bg-[#0B0F1A]">
        <div className={`h-2 rounded ${finalSignal >= 0 ? "bg-blue-500" : "bg-red-500"}`} style={{ width: `${barPct}%` }} />
      </div>
      {ensemble.disagreement ? <p className="text-xs text-yellow-400">High strategy disagreement detected {"->"} bias to HOLD.</p> : null}
    </div>
  );
}
