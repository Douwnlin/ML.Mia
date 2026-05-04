import { type ConfigFieldMeta, type ConfigGroupKey, CONFIG_GROUPS, CONFIG_FIELDS, getFieldsByGroup } from "@workspace/shared";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { Info, Unplug } from "lucide-react";

interface DynamicConfigFormProps {
  values: Record<string, unknown>;
  onChange: (key: string, value: unknown) => void;
  groupFilter?: ConfigGroupKey[];
}

function formatDisplayValue(field: ConfigFieldMeta, raw: unknown): string {
  if (raw === null || raw === undefined) return "Auto";
  const n = Number(raw);
  if (!Number.isFinite(n)) return String(raw);
  if (field.displayMultiplier) return `${Math.round(n * field.displayMultiplier)}`;
  if (field.type === "percent" && field.max !== undefined && field.max <= 1) return `${Math.round(n * 100)}`;
  if (Number.isInteger(n)) return String(n);
  return n.toFixed(2);
}

function sliderValue(field: ConfigFieldMeta, raw: unknown): number {
  const n = Number(raw ?? field.default ?? field.min ?? 0);
  if (!Number.isFinite(n)) return field.min ?? 0;
  if (field.displayMultiplier) return n * field.displayMultiplier;
  if (field.type === "percent" && field.max !== undefined && field.max <= 1) return n * 100;
  return n;
}

function sliderToValue(field: ConfigFieldMeta, slider: number): number {
  if (field.displayMultiplier) return slider / field.displayMultiplier;
  if (field.type === "percent" && field.max !== undefined && field.max <= 1) return slider / 100;
  return slider;
}

function sliderRange(field: ConfigFieldMeta): { min: number; max: number; step: number } {
  let min = field.min ?? 0;
  let max = field.max ?? 100;
  let step = field.step ?? 1;
  if (field.displayMultiplier) {
    min *= field.displayMultiplier;
    max *= field.displayMultiplier;
    step *= field.displayMultiplier;
  } else if (field.type === "percent" && (field.max ?? 100) <= 1) {
    min *= 100;
    max *= 100;
    step *= 100;
  }
  return { min, max, step };
}

function FieldControl({ field, value, onChange }: { field: ConfigFieldMeta; value: unknown; onChange: (v: unknown) => void }) {
  switch (field.type) {
    case "boolean":
      return (
        <div className="flex items-center justify-between gap-4">
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2">
              <Label className="text-sm font-medium">{field.label}</Label>
              {!field.wired && (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Unplug className="w-3 h-3 text-amber-500/70" />
                  </TooltipTrigger>
                  <TooltipContent side="right" className="max-w-[200px]">
                    <p className="text-xs">Not yet wired to the backend — cosmetic only</p>
                  </TooltipContent>
                </Tooltip>
              )}
            </div>
            {field.description && <p className="text-xs text-muted-foreground mt-0.5 leading-relaxed">{field.description}</p>}
          </div>
          <Switch
            checked={!!value}
            onCheckedChange={(v) => onChange(v)}
            className="data-[state=checked]:bg-emerald-500 shrink-0"
          />
        </div>
      );

    case "number":
    case "percent": {
      const range = sliderRange(field);
      const sv = sliderValue(field, value);
      const display = formatDisplayValue(field, value);
      return (
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Label className="text-sm font-medium">{field.label}</Label>
              {!field.wired && (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Unplug className="w-3 h-3 text-amber-500/70" />
                  </TooltipTrigger>
                  <TooltipContent side="right" className="max-w-[200px]">
                    <p className="text-xs">Not yet wired to the backend — cosmetic only</p>
                  </TooltipContent>
                </Tooltip>
              )}
            </div>
            <span className="text-sm font-mono text-muted-foreground shrink-0">
              {display}{field.unit ? field.unit : ""}
            </span>
          </div>
          <Slider
            value={[sv]}
            min={range.min}
            max={range.max}
            step={range.step}
            onValueChange={([v]) => onChange(sliderToValue(field, v))}
          />
          {field.description && <p className="text-xs text-muted-foreground leading-relaxed">{field.description}</p>}
        </div>
      );
    }

    case "select":
      return (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <Label className="text-sm font-medium">{field.label}</Label>
            {!field.wired && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Unplug className="w-3 h-3 text-amber-500/70" />
                </TooltipTrigger>
                <TooltipContent side="right" className="max-w-[200px]">
                  <p className="text-xs">Not yet wired to the backend — cosmetic only</p>
                </TooltipContent>
              </Tooltip>
            )}
          </div>
          <Select value={String(value ?? field.default ?? "")} onValueChange={(v) => onChange(v)}>
            <SelectTrigger className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(field.options ?? []).map((opt) => (
                <SelectItem key={opt.value} value={opt.value}>{opt.label}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          {field.description && <p className="text-xs text-muted-foreground leading-relaxed">{field.description}</p>}
        </div>
      );

    case "string":
    default:
      return (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <Label className="text-sm font-medium">{field.label}</Label>
            {!field.wired && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Unplug className="w-3 h-3 text-amber-500/70" />
                </TooltipTrigger>
                <TooltipContent side="right" className="max-w-[200px]">
                  <p className="text-xs">Not yet wired to the backend — cosmetic only</p>
                </TooltipContent>
              </Tooltip>
            )}
          </div>
          <Input
            value={String(value ?? "")}
            onChange={(e) => onChange(e.target.value || null)}
            className="font-mono text-sm"
          />
          {field.description && <p className="text-xs text-muted-foreground leading-relaxed">{field.description}</p>}
        </div>
      );
  }
}

export default function DynamicConfigForm({ values, onChange, groupFilter }: DynamicConfigFormProps) {
  const groups = groupFilter
    ? CONFIG_GROUPS.filter((g) => groupFilter.includes(g.key as ConfigGroupKey))
    : CONFIG_GROUPS;

  return (
    <TooltipProvider delayDuration={200}>
      <div className="space-y-6">
        {groups.map((group) => {
          const fields = getFieldsByGroup(group.key);
          if (fields.length === 0) return null;

          const wiredCount = fields.filter((f) => f.wired).length;
          const unwiredCount = fields.length - wiredCount;

          return (
            <Card key={group.key}>
              <CardHeader className="pb-4">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-lg">{group.label}</CardTitle>
                    {group.description && <CardDescription>{group.description}</CardDescription>}
                  </div>
                  <div className="flex items-center gap-2">
                    {wiredCount > 0 && (
                      <Badge variant="outline" className="text-xs border-emerald-500/30 text-emerald-400">
                        {wiredCount} active
                      </Badge>
                    )}
                    {unwiredCount > 0 && (
                      <Badge variant="outline" className="text-xs border-amber-500/30 text-amber-400">
                        {unwiredCount} pending
                      </Badge>
                    )}
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-6">
                {fields.map((field) => (
                  <div
                    key={field.key}
                    className={`${!field.wired ? "opacity-70" : ""}`}
                    data-testid={`config-field-${field.key}`}
                  >
                    <FieldControl
                      field={field}
                      value={values[field.key]}
                      onChange={(v) => onChange(field.key, v)}
                    />
                  </div>
                ))}
              </CardContent>
            </Card>
          );
        })}
      </div>
    </TooltipProvider>
  );
}
