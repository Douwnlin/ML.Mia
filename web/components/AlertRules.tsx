"use client";

import { useEffect, useState } from "react";

import { apiClient } from "@/lib/apiClient";

type RuleType = "PNL" | "DRAWDOWN" | "TRADE_COUNT" | "INACTIVITY_SEC";
type Condition = ">" | ">=" | "<" | "<=" | "==" | "!=";

type Rule = {
  id: number;
  type: RuleType;
  condition: Condition;
  value: number;
  enabled: boolean;
};

export default function AlertRules() {
  const [rules, setRules] = useState<Rule[]>([]);
  const [ruleType, setRuleType] = useState<RuleType>("PNL");
  const [condition, setCondition] = useState<Condition>(">");
  const [value, setValue] = useState("");
  const [status, setStatus] = useState("");

  const loadRules = async () => {
    const res = await apiClient.get<Rule[]>("/alert-rules");
    setRules(Array.isArray(res.data) ? res.data : []);
  };

  useEffect(() => {
    void loadRules();
  }, []);

  const addRule = async () => {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) {
      setStatus("Enter a valid numeric threshold.");
      return;
    }
    await apiClient.post("/alert-rules", { type: ruleType, condition, value: numeric, enabled: true });
    setValue("");
    setStatus("Rule added");
    void loadRules();
  };

  const removeRule = async (id: number) => {
    await apiClient.delete(`/alert-rules/${id}`);
    setStatus("Rule removed");
    void loadRules();
  };

  return (
    <div className="space-y-2 rounded-xl border border-gray-800 bg-[#121826] p-3">
      <p className="text-sm text-gray-300">Alert Rules</p>
      <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
        <select value={ruleType} onChange={(e) => setRuleType(e.target.value as RuleType)} className="rounded bg-[#0B0F1A] px-2 py-1 text-sm">
          <option value="PNL">PnL</option>
          <option value="DRAWDOWN">Drawdown</option>
          <option value="TRADE_COUNT">Trade Count</option>
          <option value="INACTIVITY_SEC">Inactivity (sec)</option>
        </select>
        <select value={condition} onChange={(e) => setCondition(e.target.value as Condition)} className="rounded bg-[#0B0F1A] px-2 py-1 text-sm">
          <option value=">">{">"}</option>
          <option value=">=">{">="}</option>
          <option value="<">{"<"}</option>
          <option value="<=">{"<="}</option>
          <option value="==">{"=="}</option>
          <option value="!=">{"!="}</option>
        </select>
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="Threshold value"
          className="rounded bg-[#0B0F1A] px-2 py-1 text-sm outline-none"
        />
      </div>
      <button type="button" onClick={() => void addRule()} className="rounded bg-blue-600 px-3 py-1 text-sm hover:bg-blue-500">
        Add Rule
      </button>
      {status ? <p className="text-xs text-gray-400">{status}</p> : null}
      <div className="max-h-48 space-y-1 overflow-y-auto">
        {rules.length ? (
          rules.map((rule) => (
            <div key={rule.id} className="flex items-center justify-between rounded bg-[#1f2937] px-2 py-1 text-xs">
              <p>
                #{rule.id} {rule.type} {rule.condition} {rule.value}
              </p>
              <button type="button" onClick={() => void removeRule(rule.id)} className="rounded bg-red-700 px-2 py-0.5 text-[11px] hover:bg-red-600">
                Remove
              </button>
            </div>
          ))
        ) : (
          <p className="text-xs text-gray-500">No user alert rules configured.</p>
        )}
      </div>
    </div>
  );
}
