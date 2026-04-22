import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  inspectTradingSignalBatch,
  type SignalInspection,
  type SignalInspectionBatchEntry,
} from "@workspace/api-client-react";
import { useToast } from "@/hooks/use-toast";
import { ToastAction } from "@/components/ui/toast";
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
import { Button } from "@/components/ui/button";
import {
  Microscope,
  ShieldCheck,
  ShieldAlert,
  ShieldOff,
  ChevronRight,
  AlertTriangle,
  RefreshCw,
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
  isRetrying,
  onRetry,
}: {
  symbol: string;
  entry: SignalInspectionBatchEntry | undefined;
  isLoading: boolean;
  isRetrying: boolean;
  onRetry: () => void;
}) {
  const data = entry?.inspection ?? null;
  const errorMsg = entry?.error ?? null;

  if (!isLoading && !data && errorMsg) {
    return (
      <TableRow
        data-testid={`row-inspector-${symbol}`}
        className="bg-red-500/5 hover:bg-red-500/10"
      >
        <TableCell className="font-bold align-top">{symbol}</TableCell>
        <TableCell colSpan={5}>
          <div className="flex items-start gap-2 text-xs text-red-400">
            <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
            <div className="flex-1 min-w-0">
              <div
                className="font-medium text-red-300"
                data-testid={`text-inspector-error-${symbol}`}
              >
                Couldn't inspect {symbol}
              </div>
              <div className="text-red-400/80 break-words">{errorMsg}</div>
            </div>
            <Button
              size="sm"
              variant="outline"
              className="h-7 px-2 border-red-500/30 text-red-300 hover:bg-red-500/10 hover:text-red-200"
              onClick={onRetry}
              disabled={isRetrying}
              data-testid={`button-inspector-retry-${symbol}`}
            >
              <RefreshCw
                className={`w-3 h-3 mr-1 ${isRetrying ? "animate-spin" : ""}`}
              />
              Retry
            </Button>
          </div>
        </TableCell>
        <TableCell className="text-right align-top">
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
          <span className="text-xs text-muted-foreground">—</span>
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
  const { data, isLoading, isError, isFetching, error, refetch } = useQuery({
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
  const failedSymbols = (data?.results ?? [])
    .filter((r) => !r.inspection && r.error)
    .map((r) => r.symbol);
  const failedCount = failedSymbols.length;
  const totalCount = symbols.length;
  const handleRetry = () => {
    void refetch();
  };

  const { toast } = useToast();
  const prevFailedRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!data) return;
    const currentFailed = new Set(failedSymbols);
    const prevFailed = prevFailedRef.current;
    const newlyFailed = failedSymbols.filter((s) => !prevFailed.has(s));
    prevFailedRef.current = currentFailed;
    if (newlyFailed.length === 0) return;
    const count = newlyFailed.length;
    toast({
      variant: "destructive",
      title: `${count} ${count === 1 ? "symbol" : "symbols"} failed to inspect`,
      description: newlyFailed.join(", "),
      action: (
        <ToastAction
          altText="Retry inspection"
          onClick={() => {
            void refetch();
          }}
          data-testid="button-toast-inspector-retry"
        >
          Retry
        </ToastAction>
      ),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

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
          <div className="flex items-center gap-3">
            <p className="text-xs text-muted-foreground">
              Per-symbol inspection — refreshes every 15s.
            </p>
            <Button
              size="sm"
              variant="outline"
              className="h-7 px-2"
              onClick={handleRetry}
              disabled={isFetching}
              data-testid="button-inspector-refresh"
            >
              <RefreshCw
                className={`w-3 h-3 mr-1 ${isFetching ? "animate-spin" : ""}`}
              />
              {isFetching ? "Refreshing" : "Refresh"}
            </Button>
          </div>
        </div>
        {isError && (
          <div
            className="mt-2 flex items-start gap-2 rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300"
            data-testid="text-inspector-batch-error"
          >
            <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
            <div className="flex-1">
              Couldn't load predictions:{" "}
              {(error as Error)?.message ?? "request failed"}
            </div>
            <Button
              size="sm"
              variant="outline"
              className="h-7 px-2 border-red-500/30 text-red-300 hover:bg-red-500/10 hover:text-red-200"
              onClick={handleRetry}
              disabled={isFetching}
              data-testid="button-inspector-batch-retry"
            >
              <RefreshCw
                className={`w-3 h-3 mr-1 ${isFetching ? "animate-spin" : ""}`}
              />
              Retry
            </Button>
          </div>
        )}
        {!isError && failedCount > 0 && (
          <div
            className="mt-2 flex items-start gap-2 rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300"
            data-testid="text-inspector-failed-summary"
          >
            <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
            <div className="flex-1">
              {failedCount} of {totalCount}{" "}
              {failedCount === 1 ? "symbol" : "symbols"} failed to load in the
              latest refresh.
            </div>
            <Button
              size="sm"
              variant="outline"
              className="h-7 px-2 border-red-500/30 text-red-300 hover:bg-red-500/10 hover:text-red-200"
              onClick={handleRetry}
              disabled={isFetching}
              data-testid="button-inspector-retry-all"
            >
              <RefreshCw
                className={`w-3 h-3 mr-1 ${isFetching ? "animate-spin" : ""}`}
              />
              Retry all
            </Button>
          </div>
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
                  isRetrying={isFetching}
                  onRetry={handleRetry}
                />
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}
