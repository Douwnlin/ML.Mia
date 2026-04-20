import { Link, useLocation } from "wouter";
import { useEffect, useState } from "react";
import { Activity, LayoutDashboard, LineChart, Settings, FlaskConical, Brain } from "lucide-react";
import { cn } from "@/lib/utils";
import { CurrencyPicker } from "@/components/currency-picker";
import { AgentActivityPanel } from "@/components/layout/agent-activity-panel";

function fmtUptime(ms: number): string {
  const totalMin = Math.max(0, Math.floor(ms / 60000));
  const w = Math.floor(totalMin / (60 * 24 * 7));
  const d = Math.floor((totalMin % (60 * 24 * 7)) / (60 * 24));
  const h = Math.floor((totalMin % (60 * 24)) / 60);
  const m = totalMin % 60;
  return `${w}w ${d}d ${h}h ${m}m`;
}

function SystemUptime() {
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    let cancelled = false;
    const API = `${import.meta.env.BASE_URL}api/system/uptime`;
    async function poll() {
      try {
        const r = await fetch(API);
        if (!r.ok) return;
        const j = (await r.json()) as { startedAt: number };
        if (!cancelled) setStartedAt(j.startedAt);
      } catch { /* ignore */ }
    }
    poll();
    const tick = setInterval(() => setNow(Date.now()), 1000);
    const repoll = setInterval(poll, 30_000);
    return () => { cancelled = true; clearInterval(tick); clearInterval(repoll); };
  }, []);

  const uptimeMs = startedAt !== null ? now - startedAt : 0;
  return (
    <div className="flex items-center justify-start text-xs">
      <div className="flex items-center gap-1.5 text-emerald-500 font-mono tabular-nums">
        <div className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
        <span>{startedAt !== null ? fmtUptime(uptimeMs) : "—"}</span>
      </div>
    </div>
  );
}

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/simulator", label: "Simulator", icon: FlaskConical },
  { href: "/portfolio", label: "Portfolio", icon: Activity },
  { href: "/learning", label: "Self-Learning", icon: Brain },
  { href: "/config", label: "Configuration", icon: Settings },
];

export function Sidebar() {
  const [location] = useLocation();

  return (
    <aside className="w-64 border-r border-border bg-sidebar flex flex-col h-screen fixed left-0 top-0">
      <div className="h-14 flex items-center px-4 border-b border-border">
        <div className="flex items-center gap-2 text-primary">
          <LineChart className="w-6 h-6" />
          <span className="font-bold text-lg tracking-tight text-[#ffffff]">MIA</span>
        </div>
      </div>
      <nav className="p-4 space-y-1 overflow-y-auto">
        <div className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-2 px-2">Menu</div>
        {NAV_ITEMS.map((item) => {
          const isActive = location === item.href || (item.href !== "/" && location.startsWith(item.href));
          const Icon = item.icon;
          
          return (
            <Link key={item.href} href={item.href}>
              <div
                className={cn(
                  "flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium transition-colors cursor-pointer",
                  isActive
                    ? "bg-sidebar-accent text-sidebar-accent-foreground"
                    : "text-muted-foreground hover:text-foreground hover:bg-sidebar-accent/50"
                )}
              >
                <Icon className="w-4 h-4" />
                {item.label}
              </div>
            </Link>
          );
        })}
      </nav>
      <AgentActivityPanel />
      <div className="p-4 border-t border-border space-y-3">
        <CurrencyPicker />
        <SystemUptime />
      </div>
    </aside>
  );
}
