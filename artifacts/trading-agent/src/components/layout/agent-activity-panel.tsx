import { useEffect, useState } from "react";
import { Activity, X, Hourglass } from "lucide-react";
import { useAgentActivity, type AgentActionKind } from "@/contexts/agent-runner-context";
import { cn } from "@/lib/utils";

function actionClass(action: AgentActionKind): string {
  if (action === "BUY") return "bg-emerald-500/10 text-emerald-500 border-emerald-500/30";
  if (action === "SELL") return "bg-red-500/10 text-red-500 border-red-500/30";
  return "bg-amber-500/10 text-amber-500 border-amber-500/30";
}

function timeAgo(ts: number, now: number): string {
  const s = Math.max(0, Math.floor((now - ts) / 1000));
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  return `${h}h ago`;
}

function fmtCountdown(ms: number): string {
  const s = Math.max(0, Math.ceil(ms / 1000));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return m > 0 ? `${m}m ${r.toString().padStart(2, "0")}s` : `${r}s`;
}

type ShutdownPhase = "idle" | "waiting-tp" | "exit-window" | "force-close" | "complete";

interface ShutdownState {
  inProgress: boolean;
  startedAt: number | null;
  phase: ShutdownPhase;
  phaseEndsAt: number | null;
  symbolsRemaining: number;
  targetSymbols: string[];
  closedSymbols: string[];
  scope: "all" | "subset";
}

interface ShutdownStatus {
  live: ShutdownState;
  paper: ShutdownState;
}

const PHASE_LABEL: Record<ShutdownPhase, string> = {
  "idle": "Idle",
  "waiting-tp": "Phase 1 · Waiting for take-profit",
  "exit-window": "Phase 2 · Exit window (best price)",
  "force-close": "Phase 3 · Forcing market close",
  "complete": "Closure complete",
};

function PhaseBanner({ mode, s, now }: { mode: "live" | "paper"; s: ShutdownState; now: number }) {
  const showAfterCompleteMs = 8000;
  if (!s.inProgress && s.phase !== "complete") return null;
  if (s.phase === "complete" && (!s.startedAt || now - s.startedAt > 60_000)) return null;
  const closedRecently = s.closedSymbols.length > 0;
  if (!s.inProgress && s.phase === "complete" && !closedRecently) return null;
  if (!s.inProgress && s.phase === "complete" && s.startedAt && now - s.startedAt > showAfterCompleteMs * 60) return null;

  const remainingMs = s.phaseEndsAt ? s.phaseEndsAt - now : 0;
  const isLive = mode === "live";
  const labelMode = isLive ? "Live" : "Paper";

  return (
    <div
      className={cn(
        "rounded-md border px-2.5 py-2 text-xs",
        s.phase === "complete"
          ? "border-emerald-500/30 bg-emerald-500/5"
          : isLive
            ? "border-amber-500/40 bg-amber-500/10"
            : "border-sky-500/40 bg-sky-500/10",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="font-medium text-foreground leading-tight flex items-center gap-1.5">
          <Hourglass className={cn("w-3.5 h-3.5", s.phase !== "complete" && "animate-pulse")} />
          {labelMode} closing {s.scope === "subset" ? "dropped assets" : "all positions"}
        </div>
        {s.phaseEndsAt && remainingMs > 0 && (
          <span className="text-[11px] font-mono font-semibold text-foreground whitespace-nowrap mt-0.5 tabular-nums">
            {fmtCountdown(remainingMs)}
          </span>
        )}
      </div>
      <div className="mt-1 text-muted-foreground leading-snug">
        {PHASE_LABEL[s.phase]}
        {s.phase !== "complete" && s.symbolsRemaining > 0 && (
          <> · {s.symbolsRemaining} open</>
        )}
        {s.phase === "complete" && (
          <> · {s.closedSymbols.length} closed</>
        )}
      </div>
      {(s.targetSymbols.length > 0 || s.closedSymbols.length > 0) && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {s.targetSymbols.map((sym) => {
            const done = s.closedSymbols.includes(sym);
            return (
              <span
                key={sym}
                className={cn(
                  "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium",
                  done
                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-500"
                    : "border-border bg-muted/40 text-foreground/80",
                )}
              >
                {sym}
                {done && <span>✓</span>}
              </span>
            );
          })}
          {s.scope === "all" && s.closedSymbols.map((sym) => (
            <span
              key={sym}
              className="inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium border-emerald-500/40 bg-emerald-500/10 text-emerald-500"
            >
              {sym}
              <span>✓</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export function AgentActivityPanel() {
  const { activity, clear } = useAgentActivity();
  const [now, setNow] = useState(() => Date.now());
  const [shutdown, setShutdown] = useState<ShutdownStatus | null>(null);

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const API = `${import.meta.env.BASE_URL}api/shutdown/status`;
    async function poll() {
      try {
        const r = await fetch(API);
        if (!r.ok) return;
        const j = (await r.json()) as ShutdownStatus;
        if (!cancelled) setShutdown(j);
      } catch {
        // ignore
      }
    }
    poll();
    const id = setInterval(poll, 1500);
    return () => { cancelled = true; clearInterval(id); };
  }, []);

  const liveBanner = shutdown?.live;
  const paperBanner = shutdown?.paper;
  const hasBanner =
    (liveBanner && (liveBanner.inProgress || (liveBanner.phase === "complete" && liveBanner.closedSymbols.length > 0))) ||
    (paperBanner && (paperBanner.inProgress || (paperBanner.phase === "complete" && paperBanner.closedSymbols.length > 0)));

  return (
    <div className="flex-1 min-h-0 flex flex-col border-t border-border">
      <div className="flex items-center justify-between px-4 pt-3 pb-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-muted-foreground uppercase tracking-wider">
          <Activity className="w-3.5 h-3.5" />
          Agent Activity
        </div>
        {activity.length > 0 && (
          <button
            onClick={clear}
            className="text-xs text-muted-foreground hover:text-foreground transition-colors"
            title="Clear"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>
      <div
        className="flex-1 min-h-0 overflow-y-auto px-3 pb-3 space-y-1.5 [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden"
      >
        {liveBanner && <PhaseBanner mode="live" s={liveBanner} now={now} />}
        {paperBanner && <PhaseBanner mode="paper" s={paperBanner} now={now} />}
        {activity.length === 0 && !hasBanner ? (
          <div className="text-xs text-muted-foreground/60 px-1 py-2 italic">
            No agent runs yet.
          </div>
        ) : (
          activity.map((e) => (
            <div
              key={e.id}
              className={cn(
                "rounded-md border px-2.5 py-2 text-xs",
                e.variant === "destructive"
                  ? "border-red-500/30 bg-red-500/5"
                  : e.mode === "live"
                    ? "border-emerald-500/20 bg-emerald-500/5"
                    : "border-sky-500/20 bg-sky-500/5"
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="font-medium text-foreground leading-tight">{e.title}</div>
                <span className="text-[10px] text-muted-foreground whitespace-nowrap mt-0.5">
                  {timeAgo(e.at, now)}
                </span>
              </div>
              <div className="mt-1 text-muted-foreground leading-snug break-words">
                {e.description}
              </div>
              {e.trades && e.trades.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {e.trades.map((t, i) => (
                    <span
                      key={`${t.symbol}-${i}`}
                      className={cn(
                        "inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium",
                        actionClass(t.action)
                      )}
                    >
                      <span className="text-foreground/80">{t.symbol}</span>
                      <span>{t.action}</span>
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
