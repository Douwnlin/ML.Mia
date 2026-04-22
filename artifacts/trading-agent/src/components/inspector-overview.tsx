import { useQuery } from "@tanstack/react-query";
import {
  inspectTradingSignalBatch,
  type SignalInspection,
  type SignalInspectionBatchEntry,
} from "@workspace/api-client-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Microscope,
  ShieldCheck,
  ShieldAlert,
  ShieldOff,
  ChevronRight,
} from "lucide-react";
import { Link } from "wouter";

function actionBadge(action: "BUY" | "SELL" | "HOLD") {
  const cls =
    action === "BUY"
      ? "bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20"
      : action === "SELL"
        ? "bg-red-500/10 text-red-500 hover:bg-red-500/20"
        : "bg-amber-500/10 text-amber-500 hover:bg-amber-500/20";
  return <Badge className={cls}>{action}</Badge>;
}

function gateSummaryBadge(gates: SignalInspection["gates"]) {
  if (!gates || gates.length === 0) {
    return (
      <Badge className="bg-muted text-muted-foreground hover:bg-muted gap-1">
        <ShieldOff className="w-3 h-3" /> N/A
      </Badge>
    );
  }
  const blocked = gates.filter((g) => g.status === "block").length;
  const passed = gates.filter((g) => g.status === "pass").length;
  if (blocked > 0) {
    return (
      <Badge
        className="bg-red-500/10 text-red-500 hover:bg-red-500/20 gap-1"
        title={gates
          .filter((g) => g.status === "block")
          .map((g) => `${g.name}: ${g.detail}`)
          .join("\n")}
      >
        <ShieldAlert className="w-3 h-3" />
        {blocked} BLOCK
      </Badge>
    );
  }
  return (
    <Badge
      className="bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20 gap-1"
      title={gates.map((g) => `${g.name}: ${g.detail}`).join("\n")}
    >
      <ShieldCheck className="w-3 h-3" /> {passed} PASS
    </Badge>
  );
}

function InspectorRow({
  symbol,
  entry,
  isLoading,
}: {
  symbol: string;
  entry: SignalInspectionBatchEntry | undefined;
  isLoading: boolean;
}) {
  const data = entry?.inspection ?? null;
  const errorMsg = entry?.error ?? null;

  return (
    <TableRow data-testid={`row-inspector-${symbol}`}>
      <TableCell className="font-bold">{symbol}</TableCell>
      <TableCell>
        {isLoading ? (
          <Skeleton className="h-5 w-14" />
        ) : data ? (
          actionBadge(data.signal)
        ) : (
          <span className="text-xs text-muted-foreground">—</span>
        )}
      </TableCell>
      <TableCell>
        {isLoading ? (
          <Skeleton className="h-5 w-14" />
        ) : data ? (
          <div className="flex items-center gap-2">
            {actionBadge(data.finalAction)}
            {data.finalAction !== data.signal && (
              <span className="text-[10px] uppercase tracking-wider text-red-500">
                gated
              </span>
            )}
          </div>
        ) : (
          <span className="text-xs text-muted-foreground">—</span>
        )}
      </TableCell>
      <TableCell className="text-right font-mono">
        {isLoading ? (
          <Skeleton className="h-5 w-12 ml-auto" />
        ) : data ? (
          data.pwinModelExists ? (
            data.pwin.toFixed(2)
          ) : (
            <span className="text-xs text-muted-foreground">untrained</span>
          )
        ) : (
          "—"
        )}
      </TableCell>
      <TableCell className="text-right font-mono">
        {isLoading ? (
          <Skeleton className="h-5 w-8 ml-auto" />
        ) : (
          (data?.tradeGrade ?? "—")
        )}
      </TableCell>
      <TableCell>
        {isLoading ? (
          <Skeleton className="h-5 w-20" />
        ) : data ? (
          gateSummaryBadge(data.gates)
        ) : (
          <span
            className="text-xs text-red-500"
            title={errorMsg ?? undefined}
          >
            error
          </span>
        )}
      </TableCell>
      <TableCell className="text-right">
        <Link
          href={`/chart/${symbol}`}
          className="inline-flex items-center text-xs text-sky-300 hover:text-sky-200"
          data-testid={`link-inspector-${symbol}`}
        >
          Open
          <ChevronRight className="w-3.5 h-3.5" />
        </Link>
      </TableCell>
    </TableRow>
  );
}

export function InspectorOverview({ symbols }: { symbols: string[] }) {
  // One batch request for all watched symbols instead of N parallel hooks.
  // The query key includes the sorted symbol list so adding/removing a watch
  // refetches automatically. Per-symbol failures come back inside `results`
  // so they don't fail the whole panel.
  const sortedKey = [...symbols].sort();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["inspectTradingSignalBatch", "live", sortedKey],
    queryFn: () =>
      inspectTradingSignalBatch({ symbols, mode: "live" }),
    enabled: symbols.length > 0,
    refetchInterval: 15000,
    staleTime: 10000,
    retry: 1,
  });

  if (symbols.length === 0) return null;

  const entriesBySymbol = new Map<string, SignalInspectionBatchEntry>();
  for (const r of data?.results ?? []) {
    entriesBySymbol.set(r.symbol, r);
  }

  return (
    <Card
      className="border-sky-400/20 mt-2"
      data-testid="card-inspector-overview"
    >
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            <Microscope className="w-4 h-4 text-sky-300" />
            <CardTitle className="text-base">What would MIA do?</CardTitle>
            <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-sky-400/10 text-sky-300 border-sky-400/20">
              Live preview
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            Per-symbol inspection — refreshes every 15s.
          </p>
        </div>
        {isError && (
          <p
            className="text-xs text-red-500 mt-2"
            data-testid="text-inspector-batch-error"
          >
            Couldn't load predictions: {(error as Error)?.message ?? "request failed"}
          </p>
        )}
      </CardHeader>
      <CardContent>
        <div className="rounded-md border border-border">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Symbol</TableHead>
                <TableHead>Raw signal</TableHead>
                <TableHead>Final action</TableHead>
                <TableHead className="text-right">p(win)</TableHead>
                <TableHead className="text-right">Grade</TableHead>
                <TableHead>Gates</TableHead>
                <TableHead className="text-right" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {symbols.map((s) => (
                <InspectorRow
                  key={s}
                  symbol={s}
                  entry={entriesBySymbol.get(s)}
                  isLoading={isLoading}
                />
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
