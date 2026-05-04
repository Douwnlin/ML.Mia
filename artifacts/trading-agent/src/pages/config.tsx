import { useGetAgentConfig, useUpdateAgentConfig, useGetSystemHealth, getGetAgentConfigQueryKey, type AgentConfig, type UpdateAgentConfigBody } from "@workspace/api-client-react";
import { CONFIG_FIELDS, CONFIG_GROUPS } from "@workspace/shared";
import { useQueryClient } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/hooks/use-toast";
import { Skeleton } from "@/components/ui/skeleton";
import { Save, ExternalLink, AlertCircle, CheckCircle2, RefreshCw, Activity, Wifi, WifiOff, AlertTriangle, Link2, Lock, Unplug, RotateCcw } from "lucide-react";
import { useState, useEffect, useMemo } from "react";
import DynamicConfigForm from "@/components/dynamic-config-form";

type StatusLevel = "online" | "offline" | "degraded" | "unknown";

function StatusIcon({ status }: { status: StatusLevel }) {
  if (status === "online") return <Wifi className="w-4 h-4 text-emerald-400" />;
  if (status === "offline") return <WifiOff className="w-4 h-4 text-red-400" />;
  if (status === "degraded") return <AlertTriangle className="w-4 h-4 text-amber-400" />;
  return <Activity className="w-4 h-4 text-slate-400" />;
}

function StatusBadge({ status }: { status: StatusLevel }) {
  const styles: Record<StatusLevel, string> = {
    online: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20",
    offline: "bg-red-500/10 text-red-400 border-red-500/20",
    degraded: "bg-amber-500/10 text-amber-400 border-amber-500/20",
    unknown: "bg-slate-500/10 text-slate-400 border-slate-500/20",
  };
  return (
    <span className={`text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider ${styles[status]}`}>
      {status}
    </span>
  );
}

export default function Config() {
  const { toast } = useToast();
  const qc = useQueryClient();
  const { data: config, isLoading } = useGetAgentConfig();
  const updateConfig = useUpdateAgentConfig();
  const invalidateConfig = () => qc.invalidateQueries({ queryKey: getGetAgentConfigQueryKey() });
  const { data: systemHealth, isLoading: healthLoading, refetch: refetchHealth, isFetching: healthFetching } =
    useGetSystemHealth({ query: { refetchInterval: 5000 } });

  const [formValues, setFormValues] = useState<Record<string, unknown>>({});
  const [coinbaseKey, setCoinbaseKey] = useState("");
  const [coinbaseSecret, setCoinbaseSecret] = useState("");
  const [coinbaseSaving, setCoinbaseSaving] = useState(false);
  const [externalModelUrl, setExternalModelUrl] = useState("");

  useEffect(() => {
    if (config) {
      const vals: Record<string, unknown> = {};
      for (const field of CONFIG_FIELDS) {
        if (field.key in (config as Record<string, unknown>)) {
          vals[field.key] = (config as Record<string, unknown>)[field.key];
        }
      }
      vals["externalModelUrl"] = (config as Record<string, unknown>)["externalModelUrl"] ?? "";
      setFormValues(vals);
      setExternalModelUrl(String((config as Record<string, unknown>)["externalModelUrl"] ?? ""));
    }
  }, [config]);

  const dirtyKeys = useMemo(() => {
    if (!config) return new Set<string>();
    const dirty = new Set<string>();
    const cfgAny = config as Record<string, unknown>;
    for (const [key, val] of Object.entries(formValues)) {
      if (key === "externalModelUrl") continue;
      if (JSON.stringify(cfgAny[key]) !== JSON.stringify(val)) {
        dirty.add(key);
      }
    }
    if (externalModelUrl !== String(cfgAny["externalModelUrl"] ?? "")) {
      dirty.add("externalModelUrl");
    }
    return dirty;
  }, [config, formValues, externalModelUrl]);

  const handleFieldChange = (key: string, value: unknown) => {
    setFormValues((prev) => ({ ...prev, [key]: value }));
  };

  const handleSave = () => {
    const patch: Record<string, unknown> = {};
    for (const key of dirtyKeys) {
      if (key === "externalModelUrl") {
        patch[key] = externalModelUrl || null;
      } else {
        patch[key] = formValues[key];
      }
    }
    if (Object.keys(patch).length === 0) {
      toast({ title: "No Changes", description: "Nothing to save." });
      return;
    }
    updateConfig.mutate({ data: patch as UpdateAgentConfigBody }, {
      onSuccess: () => {
        toast({ title: "Configuration Saved", description: `${Object.keys(patch).length} field(s) updated.` });
        invalidateConfig();
      },
      onError: () => {
        toast({ title: "Save Failed", description: "Could not update agent configuration.", variant: "destructive" });
      },
    });
  };

  const handleReset = () => {
    if (config) {
      const vals: Record<string, unknown> = {};
      for (const field of CONFIG_FIELDS) {
        if (field.key in (config as Record<string, unknown>)) {
          vals[field.key] = (config as Record<string, unknown>)[field.key];
        }
      }
      setFormValues(vals);
      setExternalModelUrl(String((config as Record<string, unknown>)["externalModelUrl"] ?? ""));
    }
  };

  const handleSaveCoinbase = () => {
    setCoinbaseSaving(true);
    updateConfig.mutate(
      { data: { coinbaseApiKey: coinbaseKey || null, coinbaseApiSecret: coinbaseSecret || null } },
      {
        onSuccess: () => {
          toast({ title: "Coinbase Credentials Saved", description: "Your API key and secret have been stored." });
          setCoinbaseKey("");
          setCoinbaseSecret("");
          setCoinbaseSaving(false);
          invalidateConfig();
        },
        onError: () => {
          toast({ title: "Save Failed", description: "Could not save Coinbase credentials.", variant: "destructive" });
          setCoinbaseSaving(false);
        },
      }
    );
  };

  const handleDisconnectCoinbase = () => {
    updateConfig.mutate(
      { data: { coinbaseApiKey: null, coinbaseApiSecret: null } },
      {
        onSuccess: () => {
          toast({ title: "Coinbase Disconnected", description: "Credentials have been removed." });
          invalidateConfig();
        },
      }
    );
  };

  if (isLoading) {
    return <div className="p-6 space-y-4"><Skeleton className="h-10 w-48" /><Skeleton className="h-[400px] w-full max-w-3xl" /></div>;
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Agent Configuration</h1>
          <p className="text-muted-foreground mt-1">
            Schema-driven control panel — {CONFIG_FIELDS.length} fields across {CONFIG_GROUPS.length} groups
          </p>
        </div>
        <div className="flex items-center gap-2">
          {dirtyKeys.size > 0 && (
            <Badge variant="outline" className="text-xs border-amber-500/30 text-amber-400 animate-pulse">
              {dirtyKeys.size} unsaved
            </Badge>
          )}
          <Button variant="ghost" size="sm" onClick={handleReset} disabled={dirtyKeys.size === 0}>
            <RotateCcw className="w-3.5 h-3.5 mr-1" />
            Reset
          </Button>
          <Button onClick={handleSave} disabled={updateConfig.isPending || dirtyKeys.size === 0}>
            {updateConfig.isPending
              ? <div className="w-4 h-4 mr-2 border-2 border-t-transparent border-white rounded-full animate-spin" />
              : <Save className="w-4 h-4 mr-2" />}
            Save{dirtyKeys.size > 0 ? ` (${dirtyKeys.size})` : ""}
          </Button>
        </div>
      </div>

      <DynamicConfigForm
        values={formValues}
        onChange={handleFieldChange}
      />

      <Card className="border-cyan-500/30">
        <CardHeader>
          <div className="flex items-center gap-2">
            <ExternalLink className="w-4 h-4 text-cyan-400" />
            <CardTitle>External ML Model</CardTitle>
          </div>
          <CardDescription>
            Connect your own model via HTTP. When set, this overrides the built-in strategy for all signal and trade decisions.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label>Model Endpoint URL</Label>
            <Input
              placeholder="http://localhost:8000/predict"
              value={externalModelUrl}
              onChange={(e) => setExternalModelUrl(e.target.value)}
              className="font-mono text-sm"
            />
            <p className="text-xs text-muted-foreground">
              Your server will receive a POST request with <code className="text-cyan-400">{"{ symbol, price, indicators }"}</code> and must return <code className="text-cyan-400">{"{ signal: \"BUY\"|\"SELL\"|\"HOLD\", confidence: 0-1, reasoning: string[] }"}</code>
            </p>
          </div>

          {externalModelUrl ? (
            <div className="flex items-center gap-2 text-sm text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 rounded-md px-3 py-2">
              <CheckCircle2 className="w-4 h-4" />
              External model active — built-in strategy is overridden
            </div>
          ) : (
            <div className="flex items-center gap-2 text-sm text-muted-foreground bg-muted/30 border border-border rounded-md px-3 py-2">
              <AlertCircle className="w-4 h-4" />
              No external model configured — using built-in strategy
            </div>
          )}
        </CardContent>
      </Card>

      <Card className="border-orange-500/30">
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Link2 className="w-4 h-4 text-orange-400" />
              <CardTitle>Coinbase Integration</CardTitle>
              {(config as Record<string, unknown>)?.coinbaseConnected ? (
                <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-emerald-500/10 text-emerald-400 border-emerald-500/20">
                  Connected
                </span>
              ) : (
                <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded border uppercase tracking-wider bg-slate-500/10 text-slate-400 border-slate-500/20">
                  Not Connected
                </span>
              )}
            </div>
            {(config as Record<string, unknown>)?.coinbaseConnected && (
              <Button variant="ghost" size="sm" className="text-red-400 hover:text-red-300 hover:bg-red-500/10 h-7 px-2 text-xs" onClick={handleDisconnectCoinbase}>
                Disconnect
              </Button>
            )}
          </div>
          <CardDescription>
            Connect your Coinbase Advanced Trade API credentials to enable real fund withdrawals and transfers.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {(config as Record<string, unknown>)?.coinbaseConnected ? (
            <div className="space-y-3">
              <div className="flex items-start gap-3 bg-emerald-500/5 border border-emerald-500/20 rounded-lg px-4 py-3 text-sm">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-emerald-400">Coinbase account connected</p>
                  <p className="text-muted-foreground mt-0.5">
                    API Key: <span className="font-mono">{(config as Record<string, unknown>)?.coinbaseApiKey as string}</span>
                  </p>
                  <p className="text-muted-foreground">
                    Secret: <span className="font-mono">{(config as Record<string, unknown>)?.coinbaseApiSecret as string}</span>
                  </p>
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-start gap-3 bg-orange-500/5 border border-orange-500/20 rounded-lg px-4 py-3 text-sm">
                <AlertCircle className="w-4 h-4 text-orange-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-orange-400">Credentials required</p>
                  <p className="text-muted-foreground mt-0.5">
                    Generate an API key at{" "}
                    <a href="https://www.coinbase.com/settings/api" target="_blank" rel="noopener noreferrer" className="text-orange-400 underline underline-offset-2">
                      coinbase.com/settings/api
                    </a>{" "}
                    with <strong>wallet:transfers:send</strong> and <strong>wallet:withdrawals:make</strong> permissions.
                  </p>
                </div>
              </div>

              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label className="flex items-center gap-1.5">
                    <Lock className="w-3 h-3 text-muted-foreground" /> API Key
                  </Label>
                  <Input type="password" placeholder="Paste your Coinbase API key" value={coinbaseKey} onChange={(e) => setCoinbaseKey(e.target.value)} className="font-mono text-sm" autoComplete="off" />
                </div>
                <div className="space-y-1.5">
                  <Label className="flex items-center gap-1.5">
                    <Lock className="w-3 h-3 text-muted-foreground" /> API Secret
                  </Label>
                  <Input type="password" placeholder="Paste your Coinbase API secret" value={coinbaseSecret} onChange={(e) => setCoinbaseSecret(e.target.value)} className="font-mono text-sm" autoComplete="off" />
                </div>
              </div>

              <div className="flex justify-end">
                <Button onClick={handleSaveCoinbase} disabled={coinbaseSaving || !coinbaseKey || !coinbaseSecret} className="bg-orange-600 hover:bg-orange-700 text-white">
                  {coinbaseSaving ? <div className="w-4 h-4 mr-2 border-2 border-t-transparent rounded-full animate-spin" /> : <Link2 className="w-4 h-4 mr-2" />}
                  Connect Coinbase
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-primary" />
              <CardTitle>System Health</CardTitle>
              {systemHealth && (
                <span className={`text-xs font-mono font-bold px-2 py-0.5 rounded border uppercase tracking-wider ${
                  systemHealth.overall === "healthy"
                    ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
                    : systemHealth.overall === "degraded"
                    ? "bg-amber-500/10 text-amber-400 border-amber-500/20"
                    : "bg-red-500/10 text-red-400 border-red-500/20"
                }`}>
                  {systemHealth.overall}
                </span>
              )}
            </div>
            <Button variant="ghost" size="sm" onClick={() => refetchHealth()} disabled={healthFetching} className="h-7 px-2 text-muted-foreground hover:text-foreground">
              <RefreshCw className={`w-3.5 h-3.5 ${healthFetching ? "animate-spin" : ""}`} />
            </Button>
          </div>
          <CardDescription>Live status of all ML brain functions</CardDescription>
        </CardHeader>
        <CardContent>
          {healthLoading ? (
            <div className="space-y-3">
              {Array.from({ length: 7 }).map((_, i) => (
                <Skeleton key={i} className="h-14 w-full" />
              ))}
            </div>
          ) : systemHealth ? (
            <div className="space-y-2">
              {systemHealth.components.map((component) => (
                <div
                  key={component.name}
                  className={`flex items-start gap-3 px-4 py-3 rounded-lg border transition-colors ${
                    component.status === "online"
                      ? "border-emerald-500/15 bg-emerald-500/5"
                      : component.status === "offline"
                      ? "border-red-500/15 bg-red-500/5"
                      : component.status === "degraded"
                      ? "border-amber-500/15 bg-amber-500/5"
                      : "border-border bg-muted/20"
                  }`}
                >
                  <div className="mt-0.5 shrink-0">
                    <StatusIcon status={component.status as StatusLevel} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-semibold text-foreground">{component.name}</span>
                      <StatusBadge status={component.status as StatusLevel} />
                      {component.latencyMs !== null && component.latencyMs !== undefined && (
                        <span className="text-xs text-muted-foreground font-mono">{component.latencyMs}ms</span>
                      )}
                    </div>
                    {component.detail && (
                      <p className="text-xs text-muted-foreground mt-0.5 leading-relaxed">{component.detail}</p>
                    )}
                  </div>
                </div>
              ))}
              <p className="text-xs text-muted-foreground text-right pt-1">
                Last checked {new Date(systemHealth.checkedAt).toLocaleTimeString()}
              </p>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-sm text-muted-foreground py-4 justify-center">
              <AlertCircle className="w-4 h-4" />
              Could not load system health — check API server
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
