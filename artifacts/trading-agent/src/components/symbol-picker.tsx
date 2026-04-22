import { useEffect, useMemo, useState } from "react";
import {
  useGetAllSymbolsCatalog,
  useUpdateSelectedSymbols,
  useAutoSelectSymbols,
  getGetWatchlistQueryKey,
  getGetAllSymbolsCatalogQueryKey,
} from "@workspace/api-client-react";
import { Input } from "@/components/ui/input";
import { Search } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Activity, Sparkles, TrendingDown, TrendingUp, Check, Compass, Trophy, Shuffle } from "lucide-react";
import { useToast } from "@/hooks/use-toast";
import { useCurrency } from "@/contexts/currency-context";

const MAX_SELECTED = 6;

interface SymbolPickerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialSelected: string[];
  accent?: "sky" | "emerald";
  /** Which page's selection this picker writes to. Defaults to "live" (Dashboard). */
  mode?: "live" | "paper";
  /** When true, all mutating actions (toggle/auto-pick/save) are disabled. */
  locked?: boolean;
}

export function SymbolPicker({ open, onOpenChange, initialSelected, accent = "sky", mode = "live", locked = false }: SymbolPickerProps) {
  const { toast } = useToast();
  const { format: formatCurrency } = useCurrency();
  const queryClient = useQueryClient();
  const { data: all, isLoading } = useGetAllSymbolsCatalog({ query: { queryKey: getGetAllSymbolsCatalogQueryKey(), enabled: open } });
  const updateSelected = useUpdateSelectedSymbols();
  const autoSelect = useAutoSelectSymbols();

  const [picks, setPicks] = useState<string[]>(initialSelected);
  const [query, setQuery] = useState("");
  const [pickingMode, setPickingMode] = useState<null | "auto" | "explorer" | "performance" | "rotation">(null);
  const API_BASE = `${import.meta.env.BASE_URL}api`;
  // Reset local picks only when the dialog transitions to open — avoid wiping
  // unsaved edits when the parent's watchlist refetches every 30s.
  useEffect(() => {
    if (open) {
      setPicks(initialSelected);
      setQuery("");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const filtered = useMemo(() => {
    if (!all) return [];
    const q = query.trim().toUpperCase();
    if (!q) return all;
    return all.filter((s: { symbol: string; name: string }) =>
      s.symbol.toUpperCase().includes(q) ||
      s.name.toUpperCase().includes(q)
    );
  }, [all, query]);

  const accentBtn = accent === "emerald"
    ? "bg-emerald-600 text-white hover:bg-emerald-700"
    : "bg-sky-500 text-white hover:bg-sky-600";
  const accentRing = accent === "emerald" ? "ring-emerald-500/60 bg-emerald-500/5" : "ring-sky-400/60 bg-sky-400/5";

  const toggle = (sym: string) => {
    if (locked) {
      toast({ title: "Agent is running", description: "Stop the agent before changing assets.", variant: "destructive" });
      return;
    }
    setPicks(p => {
      if (p.includes(sym)) return p.filter(s => s !== sym);
      if (p.length >= MAX_SELECTED) {
        toast({ title: "Maximum reached", description: `You can select up to ${MAX_SELECTED} assets.`, variant: "destructive" });
        return p;
      }
      return [...p, sym];
    });
  };

  const handleSave = () => {
    if (locked) {
      toast({ title: "Agent is running", description: "Stop the agent before saving asset changes.", variant: "destructive" });
      return;
    }
    if (picks.length === 0) {
      toast({ title: "Pick at least one", description: "Select 1–5 assets to trade.", variant: "destructive" });
      return;
    }
    // Write only to this page's mode-specific selection.
    updateSelected.mutate({ data: { symbols: picks, mode } as { symbols: string[]; mode: "live" | "paper" } }, {
      onSuccess: () => {
        queryClient.invalidateQueries({ queryKey: getGetWatchlistQueryKey() });
        toast({
          title: `${mode === "paper" ? "Simulator" : "Dashboard"} assets updated`,
          description: `Trading ${picks.length} asset${picks.length > 1 ? "s" : ""}: ${picks.join(", ")}`,
        });
        onOpenChange(false);
      },
      onError: () => toast({ title: "Save failed", description: "Could not update selected assets.", variant: "destructive" }),
    });
  };

  const pickerMode = mode;
  const runAutoSelect = async (mode: "auto" | "explorer" | "performance" | "rotation") => {
    if (locked) {
      toast({ title: "Agent is running", description: "Stop the agent before auto-picking assets.", variant: "destructive" });
      return;
    }
    setPickingMode(mode);
    try {
      const res = await fetch(`${API_BASE}/market/auto-select`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // `mode` here is the picking strategy; `target` scopes the write to this page only.
        body: JSON.stringify({ mode, target: pickerMode }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const result = await res.json() as {
        selected: string[];
        mode: "explorer" | "performance" | "rotation";
        rationale: Array<{ symbol: string; signal: string; changePercent: number; roiPct?: number; winRate?: number; samples?: number; score?: number }>;
      };
      setPicks(result.selected);
      queryClient.invalidateQueries({ queryKey: getGetWatchlistQueryKey() });
      const modeLabel = result.mode === "rotation" ? "Rotation-aware"
        : result.mode === "performance" ? "Performance"
        : "Asset Explorer";
      const desc = result.rationale.map(r => {
        if (result.mode === "rotation") {
          return `${r.symbol} (score ${(r.score ?? 0).toFixed(1)}, ${r.samples ?? 0} trades, win ${(r.winRate ?? 0).toFixed(0)}%)`;
        }
        if (result.mode === "performance" && typeof r.roiPct === "number") {
          return `${r.symbol} (ROI ${r.roiPct >= 0 ? "+" : ""}${r.roiPct.toFixed(1)}%, ${r.samples ?? 0} trades)`;
        }
        return `${r.symbol} (${r.signal}, ${r.changePercent >= 0 ? "+" : ""}${r.changePercent.toFixed(2)}%)`;
      }).join(" · ");
      toast({ title: `${modeLabel}: top ${result.selected.length} saved`, description: desc });
      onOpenChange(false);
    } catch {
      toast({ title: "Auto-select failed", description: "Could not pick assets.", variant: "destructive" });
    } finally {
      setPickingMode(null);
    }
  };

  const handleAutoSelect = () => { void runAutoSelect("auto"); };
  const handleExplorer = () => { void runAutoSelect("explorer"); };
  const handlePerformance = () => { void runAutoSelect("performance"); };
  const handleRotation = () => { void runAutoSelect("rotation"); };
  const isPickingAny = pickingMode !== null || autoSelect.isPending;
  const actionDisabled = isPickingAny || locked;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl max-h-[80vh] overflow-hidden flex flex-col">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            Manage Market Assets
            <Badge variant="outline" className="font-mono">{picks.length}/{MAX_SELECTED}</Badge>
          </DialogTitle>
          <DialogDescription>
            Pick up to {MAX_SELECTED} assets. The agent will trade all selected assets simultaneously when you Run.
          </DialogDescription>
        </DialogHeader>

        {locked && (
          <div className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            Agent is currently running — stop it before changing asset selection.
          </div>
        )}

        <div className="flex flex-col sm:flex-row sm:items-center gap-3 border-b border-border pb-3">
          <div className="relative flex-1">
            <Search className="w-4 h-4 absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none" />
            <Input
              placeholder="Search symbol or name…"
              className="pl-8"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <Button
              variant="outline"
              size="sm"
              onClick={handleAutoSelect}
              disabled={actionDisabled}
              title={locked ? "Stop the agent to auto-pick" : "Server picks Explorer or Performance based on how much it has learned so far"}
            >
              {pickingMode === "auto" ? <Activity className="w-4 h-4 mr-1.5 animate-spin" /> : <Sparkles className="w-4 h-4 mr-1.5" />}
              Auto-pick top {MAX_SELECTED}
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={handleExplorer}
              disabled={actionDisabled}
              title={locked ? "Stop the agent to auto-pick" : "Picks volatile + under-tested assets to gather more lessons"}
            >
              {pickingMode === "explorer" ? <Activity className="w-4 h-4 mr-1.5 animate-spin" /> : <Compass className="w-4 h-4 mr-1.5" />}
              Asset Explorer
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={handlePerformance}
              disabled={actionDisabled}
              title={locked ? "Stop the agent to auto-pick" : "Picks the strongest historical ROI / win-rate symbols"}
            >
              {pickingMode === "performance" ? <Activity className="w-4 h-4 mr-1.5 animate-spin" /> : <Trophy className="w-4 h-4 mr-1.5" />}
              Performance
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={handleRotation}
              disabled={actionDisabled}
              title={locked ? "Stop the agent to auto-pick" : "Ranks the entire universe with the rotation engine's scorer (winRate, mean PnL, drawdown, loss-streak). Disabled assets are demoted."}
            >
              {pickingMode === "rotation" ? <Activity className="w-4 h-4 mr-1.5 animate-spin" /> : <Shuffle className="w-4 h-4 mr-1.5" />}
              Rotation-aware
            </Button>
          </div>
        </div>

        <div className="text-xs text-muted-foreground">
          Current picks: <span className="font-mono text-foreground">{picks.join(", ") || "none"}</span>
        </div>

        <div className="overflow-y-auto -mx-1 px-1 grid grid-cols-1 sm:grid-cols-2 gap-2 py-2">
          {isLoading && <div className="col-span-2 text-sm text-muted-foreground py-6 text-center">Loading universe…</div>}
          {!isLoading && filtered.length === 0 && (
            <div className="col-span-2 text-sm text-muted-foreground py-6 text-center">No matches for "{query}".</div>
          )}
          {filtered.map(sym => {
            const checked = picks.includes(sym.symbol);
            return (
              <button
                key={sym.symbol}
                type="button"
                onClick={() => toggle(sym.symbol)}
                disabled={locked}
                className={`text-left rounded-md border border-border px-3 py-2.5 transition-all ${checked ? `ring-2 ${accentRing}` : "hover:border-foreground/30"} ${locked ? "opacity-60 cursor-not-allowed" : ""}`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-bold">{sym.symbol}</span>
                    <Badge className={
                      sym.signal === "BUY" ? "bg-emerald-500/10 text-emerald-500" :
                      sym.signal === "SELL" ? "bg-red-500/10 text-red-500" :
                      "bg-amber-500/10 text-amber-500"
                    }>{sym.signal}</Badge>
                  </div>
                  {checked && <Check className="w-4 h-4 text-foreground" />}
                </div>
                <div className="text-xs text-muted-foreground mt-0.5 truncate">{sym.name}</div>
                <div className="flex items-center justify-between mt-1.5">
                  <span className="font-mono text-sm">{formatCurrency(sym.currentPrice)}</span>
                  <span className={`text-xs font-mono flex items-center gap-1 ${sym.change >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                    {sym.change >= 0 ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                    {sym.changePercent > 0 ? "+" : ""}{sym.changePercent.toFixed(2)}%
                  </span>
                </div>
              </button>
            );
          })}
        </div>

        <div className="flex justify-end gap-2 border-t border-border pt-3">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={handleSave} disabled={updateSelected.isPending || locked} className={accentBtn} title={locked ? "Stop the agent to save changes" : undefined}>
            {updateSelected.isPending ? <Activity className="w-4 h-4 mr-2 animate-spin" /> : null}
            Save selection
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
