"use client";

export default function DisciplinePanel({
  cooldown,
  execution,
}: {
  cooldown?: { active: boolean; remaining_sec: number; reason: string; loss_streak: number };
  execution?: { mode: string; slippage_bps: number; fill_ratio: number; note: string };
}) {
  const active = Boolean(cooldown?.active);
  const mins = Math.ceil((cooldown?.remaining_sec ?? 0) / 60);
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-3 font-semibold">Execution Discipline</h2>
      <div className="space-y-2 text-sm">
        <div className="rounded-lg bg-[#0B0F1A] p-3">
          <p>
            Cooldown: <span className={active ? "text-yellow-400" : "text-green-400"}>{active ? "ACTIVE" : "IDLE"}</span>
          </p>
          <p className="text-gray-400">
            {active ? `Waiting ${mins}m (${cooldown?.reason || "Cooldown"})` : "Ready to evaluate trades"}
          </p>
          <p className="text-xs text-gray-500">Loss streak: {cooldown?.loss_streak ?? 0}</p>
        </div>
        <div className="rounded-lg bg-[#0B0F1A] p-3">
          <p>Execution Mode: <span className="text-blue-300">{execution?.mode ?? "LIMIT"}</span></p>
          <p>Slippage: {((execution?.slippage_bps ?? 0) / 100).toFixed(3)}%</p>
          <p>Fill Ratio: {((execution?.fill_ratio ?? 1) * 100).toFixed(1)}%</p>
          {execution?.note ? <p className="text-xs text-gray-400">{execution.note}</p> : null}
        </div>
      </div>
    </div>
  );
}
