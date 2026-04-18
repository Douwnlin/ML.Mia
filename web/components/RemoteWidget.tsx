"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { apiClient } from "@/lib/apiClient";

type StatusPayload = {
  running?: boolean;
  live_running?: boolean;
  simulation_running?: boolean;
  execution_mode?: string;
  system_status?: string;
  shutdown_reason?: string;
  user_stop_requested?: boolean;
};

type Props = {
  /** Home dashboard = live session; Simulation = paper session. */
  scope: "live" | "simulation";
};

/**
 * Execution control only: arm / stop the trading session for this surface.
 * System ops (safe mode, scan, pipeline restart) live on the Control panel widget.
 */
export default function RemoteWidget({ scope }: Props) {
  const [liveRunning, setLiveRunning] = useState(false);
  const [simRunning, setSimRunning] = useState(false);
  const [executionMode, setExecutionMode] = useState("SIM");
  const [systemStatus, setSystemStatus] = useState("RUNNING");
  const [shutdownReason, setShutdownReason] = useState("");
  const [userStopRequested, setUserStopRequested] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const autoResetDoneRef = useRef(false);

  const engineArmed = liveRunning || simRunning;
  const scopeActive = scope === "live" ? liveRunning : simRunning;

  const refresh = useCallback(async () => {
    try {
      const statusRes = await apiClient.get<StatusPayload>("/status");
      const d = statusRes.data;
      setLiveRunning(Boolean(d.live_running));
      setSimRunning(Boolean(d.simulation_running));
      setExecutionMode(String(d.execution_mode || "SIM").toUpperCase());
      setSystemStatus(String(d.system_status || "RUNNING"));
      setShutdownReason(String(d.shutdown_reason || ""));
      setUserStopRequested(Boolean(d.user_stop_requested));
    } catch {
      /* transient API/proxy errors — keep last good state; next poll retries */
    }
  }, []);

  useEffect(() => {
    void refresh();
    const id = window.setInterval(() => void refresh(), 2000);
    return () => window.clearInterval(id);
  }, [refresh]);

  useEffect(() => {
    if (scope !== "simulation") return;
    if (simRunning) {
      autoResetDoneRef.current = false;
      return;
    }
    if (userStopRequested) return;
    const autoStopped =
      systemStatus.toUpperCase() === "STOPPED" ||
      (shutdownReason?.startsWith("SHUTDOWN:") ?? false);
    if (!autoStopped) return;
    if (autoResetDoneRef.current) return;
    autoResetDoneRef.current = true;
    void (async () => {
      try {
        await apiClient.post("/sim/start");
        setStatusMsg("Paper session auto-restarted (automatic stop). Use Stop paper to halt.");
        await refresh();
      } catch {
        autoResetDoneRef.current = false;
      }
    })();
  }, [scope, simRunning, userStopRequested, systemStatus, shutdownReason, refresh]);

  const start = async () => {
    if (scope === "live") {
      await apiClient.post("/execution/mode", { mode: "LIVE" });
      await apiClient.post("/trade/start");
      setStatusMsg("Live session armed (execution mode LIVE)");
    } else {
      await apiClient.post("/execution/mode", { mode: "SIM" });
      await apiClient.post("/sim/start");
      setStatusMsg("Simulation armed (execution mode SIM)");
    }
    await refresh();
  };

  const stop = async () => {
    if (scope === "live") {
      await apiClient.post("/trade/stop");
      setStatusMsg("Live session stopped (paper may still be armed)");
    } else {
      await apiClient.post("/sim/stop");
      setStatusMsg("Paper simulation stopped (live session unchanged)");
    }
    await refresh();
  };

  const title = scope === "live" ? "Remote — Live" : "Remote — Paper";
  const modeHint =
    executionMode === "LIVE"
      ? "Orders route to the exchange when live session is on."
      : "Orders route to paper / sandbox while mode is SIM.";

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <div>
        <p className="mb-2 text-sm text-gray-400">{title}</p>
        <p
          className={`mb-1 text-sm font-medium ${engineArmed ? "text-green-400" : "text-amber-400/90"}`}
        >
          {engineArmed ? "Engine armed — bot can trade" : "Engine idle — no session armed"}
        </p>
        <p className="mb-1 text-xs text-gray-500">
          Live:{" "}
          <span className={liveRunning ? "text-green-400" : "text-gray-500"}>{liveRunning ? "on" : "off"}</span>
          {" · "}
          Paper:{" "}
          <span className={simRunning ? "text-green-400" : "text-gray-500"}>{simRunning ? "on" : "off"}</span>
          {" · "}
          Mode: <span className="text-gray-300">{executionMode}</span>
        </p>
        <p className={`mb-2 text-sm ${scopeActive ? "text-green-400" : "text-red-400"}`}>
          {scope === "live" ? "Live session" : "Paper simulation"}: {scopeActive ? "RUNNING" : "STOPPED"}
        </p>
        <p className="mb-3 text-xs text-gray-500">{modeHint}</p>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => void start()}
            className="flex-1 select-none rounded bg-green-600 px-3 py-2 text-sm transition-[transform,filter] duration-150 ease-out will-change-transform touch-manipulation active:scale-[0.96] active:brightness-90"
          >
            {scope === "live" ? "Start live" : "Start paper"}
          </button>
          <button
            type="button"
            onClick={() => void stop()}
            className="flex-1 select-none rounded bg-red-600 px-3 py-2 text-sm transition-[transform,filter] duration-150 ease-out will-change-transform touch-manipulation active:scale-[0.96] active:brightness-90"
          >
            {scope === "live" ? "Stop live" : "Stop paper"}
          </button>
        </div>
        {statusMsg ? <p className="mt-2 text-xs text-gray-400">{statusMsg}</p> : null}
      </div>
    </div>
  );
}
