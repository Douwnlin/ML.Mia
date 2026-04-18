"use client";

import { useCallback, useEffect, useState } from "react";

import { apiClient } from "@/lib/apiClient";

type StatusPayload = {
  running: boolean;
  live_running?: boolean;
  simulation_running?: boolean;
  execution_mode?: string;
  system_status?: string;
  shutdown_reason?: string;
  user_stop_requested?: boolean;
};

type RuntimeFn = {
  name: string;
  status: string;
  group?: string;
  expected_frequency?: string;
  idle_allowed?: boolean;
};

type RuntimeHealthPayload = {
  functions?: RuntimeFn[];
  stability_score?: number;
  stability_simple_score?: number;
  stability_mode?: string;
  stale_ms?: number;
  fresh_online_ms?: number;
};

type SystemState = {
  mode?: string;
  safeMode?: boolean;
  execution_mode?: string;
};

type ControlRow = { enabled: boolean; locked: boolean };

type Props = {
  scope: "live" | "simulation";
};

/** Local .txt download so the report is always available to open and copy (clipboard can fail on some browsers/contexts). */
function downloadTextFile(filename: string, text: string) {
  const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export default function ControlPanel({ scope }: Props) {
  const [liveRunning, setLiveRunning] = useState(false);
  const [simRunning, setSimRunning] = useState(false);
  const [executionMode, setExecutionMode] = useState("SIM");
  const [systemStatus, setSystemStatus] = useState("RUNNING");
  const [shutdownReason, setShutdownReason] = useState("");
  const [userStopRequested, setUserStopRequested] = useState(false);

  const [functions, setFunctions] = useState<RuntimeFn[]>([]);
  const [system, setSystem] = useState<SystemState>({});
  const [controlMap, setControlMap] = useState<Record<string, ControlRow>>({});
  const [panelError, setPanelError] = useState("");
  const [stability, setStability] = useState(100);
  const [stabilityMode, setStabilityMode] = useState<string>("FULL");
  const [scanBusy, setScanBusy] = useState(false);

  const engineArmed = liveRunning || simRunning;
  const scopeActive = scope === "live" ? liveRunning : simRunning;

  const loadPanel = useCallback(async () => {
    try {
      const [hRes, sysRes, ctrlRes] = await Promise.all([
        apiClient.get<RuntimeHealthPayload>("/runtime-health"),
        apiClient.get<SystemState>("/system-state"),
        apiClient.get<Record<string, ControlRow>>("/control-state"),
      ]);
      const hp = hRes.data ?? {};
      setFunctions(Array.isArray(hp.functions) ? hp.functions : []);
      setStability(typeof hp.stability_score === "number" ? hp.stability_score : 100);
      setStabilityMode(typeof hp.stability_mode === "string" ? hp.stability_mode : "FULL");
      setSystem(sysRes.data ?? {});
      setControlMap(ctrlRes.data && typeof ctrlRes.data === "object" ? ctrlRes.data : {});
      setPanelError("");
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setPanelError(msg);
    }
  }, []);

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
      setPanelError("");
    } catch (e) {
      setPanelError(e instanceof Error ? e.message : "API unreachable");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const id = window.setInterval(() => void refresh(), 3000);
    return () => window.clearInterval(id);
  }, [refresh]);

  useEffect(() => {
    void loadPanel();
    const id = window.setInterval(() => void loadPanel(), 2000);
    return () => window.clearInterval(id);
  }, [loadPanel]);

  const action = async (name: string, act: string) => {
    try {
      await apiClient.post("/control-action", { name, action: act });
      await loadPanel();
    } catch (e: unknown) {
      const detail =
        typeof e === "object" && e !== null && "response" in e
          ? (e as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined;
      setPanelError(typeof detail === "string" ? detail : String(e));
    }
  };

  const toggleSafe = async () => {
    try {
      await apiClient.post("/toggle-safe-mode");
      await loadPanel();
    } catch (e: unknown) {
      const detail =
        typeof e === "object" && e !== null && "response" in e
          ? (e as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined;
      setPanelError(typeof detail === "string" ? detail : String(e));
    }
  };

  const restartPipelineUI = async () => {
    try {
      await apiClient.post("/restart-pipeline", { reset_sim: false });
      await loadPanel();
    } catch (e) {
      setPanelError(e instanceof Error ? e.message : String(e));
    }
  };

  const runScan = async () => {
    setScanBusy(true);
    try {
      const { data } = await apiClient.post<{ report: string; file_path: string }>("/system-scan");
      const reportText = data.report ?? "";
      downloadTextFile("mia_scan_report.txt", reportText);
      let copied = false;
      try {
        await navigator.clipboard.writeText(reportText);
        copied = true;
      } catch {
        copied = false;
      }
      alert(
        `FULL SYSTEM SCAN COMPLETE\n\n` +
          `✔ mia_scan_report.txt downloaded (check your Downloads folder — open and copy)\n` +
          `✔ Also saved on server: ${data.file_path ?? "mia_scan_report.txt"}\n` +
          (copied ? `✔ Copied to clipboard\n\n` : `⚠ Clipboard unavailable — use the downloaded file\n\n`) +
          `Paste into Cursor as needed.`,
      );
    } catch (e: unknown) {
      const detail =
        typeof e === "object" && e !== null && "response" in e
          ? (e as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : undefined;
      alert(typeof detail === "string" ? detail : e instanceof Error ? e.message : String(e));
    } finally {
      setScanBusy(false);
    }
  };

  const surface = scope === "live" ? "Live (Home)" : "Simulation";

  const uiMode = String(system.mode ?? "SIM").toUpperCase();
  const safeOn = Boolean(system.safeMode);
  const stabilityPct = Math.max(0, Math.min(100, stability));
  const barColor =
    stabilityPct > 80 ? "bg-green-500" : stabilityPct > 50 ? "bg-yellow-500" : "bg-red-500";

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <div>
        <p className="mb-1 text-sm font-medium text-gray-200">Control panel</p>
        <p className="mb-3 text-xs text-gray-500">{surface} · visibility &amp; ops (use Remote to start/stop)</p>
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
        <p className={`mb-1 text-sm ${scopeActive ? "text-green-400" : "text-red-400"}`}>
          {scope === "live" ? "Live session" : "Paper simulation"}: {scopeActive ? "RUNNING" : "STOPPED"}
        </p>
        {systemStatus.toUpperCase() === "STOPPED" || shutdownReason ? (
          <p className="text-xs text-amber-500/90">
            System: {systemStatus}
            {shutdownReason ? ` — ${shutdownReason}` : ""}
            {userStopRequested ? " (user stop requested)" : ""}
          </p>
        ) : null}
      </div>

      <div className="border-t border-gray-800 pt-3">
        <p className="mb-2 text-sm font-medium text-gray-300">System control</p>
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => void toggleSafe()}
            disabled={uiMode === "LIVE"}
            className={`text-sm ${uiMode === "LIVE" ? "cursor-not-allowed text-gray-600" : "text-yellow-400"}`}
          >
            Safe mode: {safeOn ? "ON" : "OFF"}
            {uiMode === "LIVE" ? " (LIVE)" : ""}
          </button>
          <button type="button" onClick={() => void restartPipelineUI()} className="text-sm text-blue-400">
            Restart pipeline
          </button>
          <button
            type="button"
            onClick={() => void runScan()}
            disabled={scanBusy}
            className="text-sm text-purple-400 disabled:opacity-50"
          >
            {scanBusy ? "Scanning…" : "Scan"}
          </button>
          <span className="ml-auto text-xs text-gray-400">
            Mode: <span className="text-gray-300">{uiMode}</span>
            {" · "}
            Stability: <span className="text-gray-300">{stabilityMode}</span>
          </span>
        </div>

        <div className="mb-3">
          <div className="mb-1 flex justify-between text-sm text-gray-300">
            <span>System stability (weighted)</span>
            <span>
              {stabilityPct}%{" "}
              <span className="text-xs text-gray-500">({stabilityMode})</span>
            </span>
          </div>
          <div className="h-2 w-full rounded bg-zinc-700">
            <div
              className={`h-2 rounded ${barColor}`}
              style={{ width: `${stabilityPct}%` }}
            />
          </div>
        </div>

        {panelError ? <p className="mb-2 text-xs text-red-400">{panelError}</p> : null}

        <div className="mia-inset-scroll max-h-64 space-y-1 overflow-y-auto pr-1 text-sm">
          {functions.map((fn) => {
            const ctrl = controlMap[fn.name];
            const enabled = ctrl?.enabled ?? true;
            const locked = ctrl?.locked ?? false;
            const st = fn.status;
            const color =
              st === "ONLINE"
                ? "text-green-400"
                : st === "IDLE"
                  ? "text-amber-400"
                  : st === "ERROR"
                    ? "text-orange-400"
                    : "text-red-400";
            return (
              <div key={fn.name} className="flex items-center justify-between gap-2 py-0.5">
                <span
                  className="min-w-0 truncate font-mono text-[11px] text-gray-200"
                  title={`${fn.name}${fn.expected_frequency ? ` · ${fn.expected_frequency}` : ""}${fn.idle_allowed === true ? " · may idle" : fn.idle_allowed === false ? " · continuous" : ""}`}
                >
                  {fn.name}
                </span>
                <div className="flex shrink-0 items-center gap-2">
                  <span className={`text-[11px] ${color}`}>{st}</span>
                  <button
                    type="button"
                    className="text-[11px] text-blue-400"
                    onClick={() => void action(fn.name, "restart")}
                  >
                    Restart
                  </button>
                  <button
                    type="button"
                    className="text-[11px] text-gray-300 disabled:text-gray-600"
                    disabled={locked}
                    onClick={() => void action(fn.name, enabled ? "disable" : "enable")}
                  >
                    {locked ? "LOCKED" : enabled ? "Disable" : "Enable"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
