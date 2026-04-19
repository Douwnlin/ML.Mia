import { useEffect, useState } from "react";
import { Activity, X } from "lucide-react";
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

export function AgentActivityPanel() {
  const { activity, clear } = useAgentActivity();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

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
        {activity.length === 0 ? (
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
