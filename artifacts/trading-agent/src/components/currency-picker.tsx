import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useCurrency, CURRENCY_OPTIONS, CurrencyCode } from "@/contexts/currency-context";
import { Globe, Loader2 } from "lucide-react";

export function CurrencyPicker({ compact = false }: { compact?: boolean }) {
  const { currency, setCurrency, ratesLoading, ratesError, ratesUpdatedAt } = useCurrency();

  return (
    <div className={compact ? "" : "space-y-1.5"}>
      {!compact && (
        <div className="flex items-center justify-between text-xs">
          <span className="text-muted-foreground flex items-center gap-1.5">
            <Globe className="w-3 h-3" />
            Currency
          </span>
          {ratesLoading ? (
            <span className="text-muted-foreground flex items-center gap-1">
              <Loader2 className="w-3 h-3 animate-spin" /> rates…
            </span>
          ) : ratesUpdatedAt ? (
            <span className="text-muted-foreground" title={`Rates updated ${new Date(ratesUpdatedAt).toLocaleString()}`}>
              {ratesError ? "cached" : "live"}
            </span>
          ) : ratesError ? (
            <span className="text-amber-500" title={ratesError}>fallback rates</span>
          ) : null}
        </div>
      )}
      <Select value={currency} onValueChange={(v) => setCurrency(v as CurrencyCode)}>
        <SelectTrigger className="h-8 text-xs" data-testid="currency-picker">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {CURRENCY_OPTIONS.map((opt) => (
            <SelectItem key={opt.code} value={opt.code}>
              <span className="font-mono mr-2">{opt.code}</span>
              <span className="text-muted-foreground text-xs">{opt.symbol} · {opt.label}</span>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
