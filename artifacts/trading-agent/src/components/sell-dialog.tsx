import { useEffect, useState } from "react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { useToast } from "@/hooks/use-toast";
import { useQueryClient } from "@tanstack/react-query";
import {
  useSellPosition,
  useSellSimulatorPosition,
  getGetPositionsQueryKey,
  getGetPortfolioOverviewQueryKey,
  getGetTradeHistoryQueryKey,
  getGetSimulatorPositionsQueryKey,
  getGetSimulatorOverviewQueryKey,
  getGetSimulatorTradesQueryKey,
} from "@workspace/api-client-react";
import { Activity, TrendingDown } from "lucide-react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

export type SellTarget = {
  symbol: string;
  quantity: number;
  avgCost: number;
  currentPrice: number;
};

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  target?: SellTarget | null;
  holdings?: SellTarget[];
  mode: "live" | "paper";
}

function formatCurrency(value: number) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}

export function SellDialog({ open, onOpenChange, target, holdings, mode }: Props) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const sellLive = useSellPosition();
  const sellPaper = useSellSimulatorPosition();
  const isPending = sellLive.isPending || sellPaper.isPending;

  const [qty, setQty] = useState<string>("0");
  const [selectedSymbol, setSelectedSymbol] = useState<string>("");

  // The active target: explicit prop wins, else look up from holdings list by selected symbol.
  const active: SellTarget | null = target
    ?? holdings?.find(h => h.symbol === selectedSymbol)
    ?? null;

  useEffect(() => {
    if (!open) return;
    if (target) {
      setSelectedSymbol(target.symbol);
      setQty(String(target.quantity));
    } else if (holdings && holdings.length > 0) {
      const first = holdings[0];
      setSelectedSymbol(first.symbol);
      setQty(String(first.quantity));
    } else {
      setSelectedSymbol("");
      setQty("0");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // When user changes selected symbol from the dropdown, default qty to that holding's full amount.
  useEffect(() => {
    if (!target && holdings) {
      const h = holdings.find(x => x.symbol === selectedSymbol);
      if (h) setQty(String(h.quantity));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedSymbol]);

  // Empty-holdings UI for card-level button when nothing is held
  if (!active) {
    return (
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Sell Holding</DialogTitle>
            <DialogDescription>
              You have no {mode === "paper" ? "paper " : ""}positions to sell.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button onClick={() => onOpenChange(false)}>Close</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    );
  }

  const max = active.quantity;
  const numericQty = Math.max(0, Math.min(max, Number(qty) || 0));
  const proceeds = numericQty * active.currentPrice;
  const estPnl = (active.currentPrice - active.avgCost) * numericQty;
  const accent = mode === "paper" ? "emerald" : "sky";

  const setPercent = (pct: number) => {
    if (pct >= 100) { setQty(String(max)); return; }
    const raw = (max * pct) / 100;
    // Floor to avoid rounding above max; integer assets use whole units, fractional use 8 decimals (crypto satoshi precision)
    const rounded = Number.isInteger(max) ? Math.floor(raw) : Math.floor(raw * 1e8) / 1e8;
    setQty(String(Math.min(rounded, max)));
  };

  const handleConfirm = () => {
    if (numericQty <= 0) {
      toast({ title: "Enter a quantity", description: "Quantity must be greater than zero.", variant: "destructive" });
      return;
    }
    if (numericQty > max) {
      toast({ title: "Too much", description: `You only hold ${max} ${active.symbol}.`, variant: "destructive" });
      return;
    }

    const onSuccess = (data: { quantity: number; price: number; pnl?: number | null }) => {
      const realized = data.pnl ?? 0;
      toast({
        title: `${mode === "paper" ? "Paper sold" : "Sold"} ${data.quantity} ${active.symbol}`,
        description: `${formatCurrency(data.quantity * data.price)} proceeds · Realized PnL ${realized >= 0 ? "+" : ""}${formatCurrency(realized)}`,
      });
      if (mode === "live") {
        queryClient.invalidateQueries({ queryKey: getGetPositionsQueryKey() });
        queryClient.invalidateQueries({ queryKey: getGetPortfolioOverviewQueryKey() });
        queryClient.invalidateQueries({ queryKey: getGetTradeHistoryQueryKey() });
      } else {
        queryClient.invalidateQueries({ queryKey: getGetSimulatorPositionsQueryKey() });
        queryClient.invalidateQueries({ queryKey: getGetSimulatorOverviewQueryKey() });
        queryClient.invalidateQueries({ queryKey: getGetSimulatorTradesQueryKey() });
      }
      onOpenChange(false);
    };

    const onError = () => toast({
      title: "Sell failed",
      description: "Could not complete the sell order.",
      variant: "destructive",
    });

    const body = { data: { symbol: active.symbol, quantity: numericQty } };
    if (mode === "live") {
      sellLive.mutate(body, { onSuccess, onError });
    } else {
      sellPaper.mutate(body, { onSuccess, onError });
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <TrendingDown className={`w-5 h-5 ${accent === "emerald" ? "text-emerald-500" : "text-sky-500"}`} />
            Sell {target ? active.symbol : "Holding"}
            {mode === "paper" && (
              <span className="text-[10px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                Paper
              </span>
            )}
          </DialogTitle>
          <DialogDescription>
            Holding {max} @ avg cost {formatCurrency(active.avgCost)} · current {formatCurrency(active.currentPrice)}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-2">
          {!target && holdings && holdings.length > 0 && (
            <div className="space-y-2">
              <Label htmlFor="sell-symbol">Symbol</Label>
              <Select value={selectedSymbol} onValueChange={setSelectedSymbol}>
                <SelectTrigger id="sell-symbol" className="font-mono">
                  <SelectValue placeholder="Select a holding" />
                </SelectTrigger>
                <SelectContent>
                  {holdings.map(h => (
                    <SelectItem key={h.symbol} value={h.symbol} className="font-mono">
                      <div className="flex items-center justify-between gap-4 w-full">
                        <span className="font-bold">{h.symbol}</span>
                        <span className="text-xs text-muted-foreground">
                          {h.quantity} @ {formatCurrency(h.currentPrice)}
                        </span>
                      </div>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}

          <div className="space-y-2">
            <Label htmlFor="sell-qty">Quantity to sell</Label>
            <Input
              id="sell-qty"
              type="number"
              min={0}
              max={max}
              step={Number.isInteger(max) ? 1 : 0.000001}
              value={qty}
              onChange={(e) => setQty(e.target.value)}
              className="font-mono"
            />
            <Slider
              value={[Math.min(numericQty, max)]}
              onValueChange={(v) => {
                const n = v[0];
                setQty(String(Number.isInteger(max) ? Math.round(n) : Math.round(n * 1e6) / 1e6));
              }}
              min={0}
              max={max}
              step={Number.isInteger(max) ? 1 : max / 1000}
            />
            <div className="flex gap-2">
              {[25, 50, 75, 100].map(p => (
                <Button key={p} variant="outline" size="sm" className="flex-1" onClick={() => setPercent(p)}>
                  {p}%
                </Button>
              ))}
            </div>
          </div>

          <div className="rounded-md border border-border bg-muted/20 p-3 space-y-1.5 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Estimated proceeds</span>
              <span className="font-mono font-semibold">{formatCurrency(proceeds)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Estimated realized PnL</span>
              <span className={`font-mono font-semibold ${estPnl >= 0 ? "text-emerald-500" : "text-red-500"}`}>
                {estPnl >= 0 ? "+" : ""}{formatCurrency(estPnl)}
              </span>
            </div>
            <div className="flex justify-between text-xs pt-1 border-t border-border/60 mt-1">
              <span className="text-muted-foreground">Remaining after sell</span>
              <span className="font-mono">{Number.isInteger(max) ? max - numericQty : Math.round((max - numericQty) * 1e6) / 1e6}</span>
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={isPending}>
            Cancel
          </Button>
          <Button
            onClick={handleConfirm}
            disabled={isPending || numericQty <= 0 || numericQty > max}
            className={accent === "emerald"
              ? "bg-emerald-600 text-white hover:bg-emerald-700"
              : "bg-sky-500 text-white hover:bg-sky-600"}
          >
            {isPending ? <Activity className="w-4 h-4 mr-1.5 animate-spin" /> : <TrendingDown className="w-4 h-4 mr-1.5" />}
            {isPending ? "Selling…" : `Sell ${numericQty} ${active.symbol}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
