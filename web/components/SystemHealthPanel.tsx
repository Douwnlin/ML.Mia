"use client";

export default function SystemHealthPanel({
  status,
  failsafe,
}: {
  status?: "RUNNING" | "STOPPED";
  failsafe?: { errors: number; status: "RUNNING" | "STOPPED"; reason: string };
}) {
  const isStopped = status === "STOPPED" || failsafe?.status === "STOPPED";
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-2 font-semibold">System Health</h2>
      <p>
        Status:{" "}
        <span className={isStopped ? "text-red-500" : "text-green-400"}>
          {isStopped ? "STOPPED" : "RUNNING"}
        </span>
      </p>
      <p>Errors: {failsafe?.errors ?? 0}</p>
      {isStopped && failsafe?.reason ? <p className="mt-1 text-sm text-red-400">🚨 {failsafe.reason}</p> : null}
    </div>
  );
}
