import { Link, useLocation } from "wouter";
import { Activity, LayoutDashboard, LineChart, Settings, FlaskConical, Brain } from "lucide-react";
import { cn } from "@/lib/utils";
import { CurrencyPicker } from "@/components/currency-picker";
import { AgentActivityPanel } from "@/components/layout/agent-activity-panel";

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
        <div className="flex items-center justify-between text-xs">
          <span className="text-muted-foreground">System Status</span>
          <div className="flex items-center gap-1.5 text-emerald-500">
            <div className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>Online</span>
          </div>
        </div>
      </div>
    </aside>
  );
}
