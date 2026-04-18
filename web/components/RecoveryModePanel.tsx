"use client";

type RecoveryMode = "NORMAL" | "CAUTIOUS" | "DEFENSIVE" | "RECOVERY";

function modeColor(mode: RecoveryMode): string {
  if (mode === "NORMAL") return "text-green-400";
  if (mode === "CAUTIOUS") return "text-yellow-400";
  if (mode === "DEFENSIVE") return "text-orange-400";
  return "text-red-400";
}

export default function RecoveryModePanel({
  mode,
  drawdown,
}: {
  mode: RecoveryMode;
  drawdown: number;
}) {
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-2 font-semibold">Recovery Mode</h2>
      <p>
        Status: <span className={modeColor(mode)}>{mode}</span>
      </p>
      <p>Drawdown: {(drawdown * 100).toFixed(2)}%</p>
    </div>
  );
}
