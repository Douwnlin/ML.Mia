import { useEffect, useState } from "react";
import { useGetAgentConfig, useUpdateAgentConfig, getGetAgentConfigQueryKey } from "@workspace/api-client-react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Layers } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/hooks/use-toast";

interface Props {
  /** @deprecated retained for backwards compatibility; no longer caps the dropdown */
  available?: number;
  accent?: "sky" | "emerald";
}

export function ConcurrentTradesPicker({ accent = "sky" }: Props) {
  const { data: config } = useGetAgentConfig();
  const update = useUpdateAgentConfig();
  const qc = useQueryClient();
  const { toast } = useToast();
  const serverValue = config?.maxConcurrentTrades ?? 6;
  const [value, setValue] = useState<number>(serverValue);

  useEffect(() => {
    setValue(serverValue);
  }, [serverValue]);

  // Always allow choosing 1-6 regardless of how many symbols are currently
  // selected. The selection cap is enforced separately in SymbolPicker.
  const max = 6;
  const options = Array.from({ length: max }, (_, i) => i + 1);
  const effective = Math.min(Math.max(1, value), max);

  const accentClass =
    accent === "emerald"
      ? "border-emerald-500/30 text-emerald-300 hover:bg-emerald-500/10"
      : "border-sky-400/30 text-sky-300 hover:bg-sky-400/10";

  const onChange = (v: string) => {
    const n = Number(v);
    setValue(n);
    update.mutate(
      { data: { maxConcurrentTrades: n } },
      {
        onSuccess: () => qc.invalidateQueries({ queryKey: getGetAgentConfigQueryKey() }),
        onError: () => {
          setValue(serverValue);
          toast({ title: "Failed to update", description: "Could not save concurrent trade limit.", variant: "destructive" });
        },
      },
    );
  };

  return (
    <div className="flex items-center gap-1.5">
      <Layers className={`w-3.5 h-3.5 ${accent === "emerald" ? "text-emerald-400" : "text-sky-400"}`} />
      <span className="text-xs text-muted-foreground hidden sm:inline">Trade up to</span>
      <Select value={String(effective)} onValueChange={onChange}>
        <SelectTrigger
          className={`h-8 w-[96px] text-xs font-mono ${accentClass}`}
          data-testid="concurrent-trades-picker"
        >
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((n) => (
            <SelectItem key={n} value={String(n)} className="text-xs font-mono">
              {n} {n === 1 ? "asset" : "assets"}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
