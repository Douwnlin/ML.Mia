"use client";

import { EXECUTION_TIMEFRAMES, formatExecutionTimeframeLabel, type ExecutionTimeframe } from "@/lib/executionTimeframe";

type Props = {
  value: ExecutionTimeframe;
  onChange: (tf: ExecutionTimeframe) => void;
  /** When value is *auto*, last resolved candle interval from the bot (GET /account or /status). */
  effectiveTimeframe?: string | null;
  disabled?: boolean;
};

export default function TimeframeSelector({ value, onChange, effectiveTimeframe, disabled }: Props) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-gray-500">Execution TF</span>
        <div className="inline-flex flex-wrap rounded-lg border border-gray-700 bg-[#0B0F1A] p-0.5">
          {EXECUTION_TIMEFRAMES.map((tf) => (
            <button
              key={tf}
              type="button"
              disabled={disabled}
              onClick={() => onChange(tf)}
              title={
                tf === "auto"
                  ? "Bot picks 1m, 5m, or 15m each cycle from recent volatility — more reactive when markets move fast."
                  : undefined
              }
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                tf === "auto"
                  ? value === tf
                    ? "bg-emerald-600/90 text-white shadow"
                    : "text-emerald-300/90 hover:bg-[#1A2235] hover:text-emerald-200"
                  : value === tf
                    ? "bg-blue-600/80 text-white shadow"
                    : "text-gray-400 hover:bg-[#1A2235] hover:text-gray-200"
              } disabled:cursor-not-allowed disabled:opacity-50`}
            >
              {tf === "auto" ? "Auto" : tf}
            </button>
          ))}
        </div>
      </div>
      <p className="text-[11px] leading-snug text-gray-500">
        {value === "auto" ? (
          <>
            <span className="text-emerald-400/90">Adaptive:</span> ensemble + alignment run on the interval the bot
            selects from live 1m volatility
            {effectiveTimeframe ? (
              <>
                {" "}
                — currently <span className="font-mono text-gray-300">{effectiveTimeframe}</span>
              </>
            ) : (
              " (starts after the sim loop resolves a bar)."
            )}
          </>
        ) : (
          <>Fixed candle interval for decisions and chart.</>
        )}
      </p>
      <p className="sr-only" aria-live="polite">
        {formatExecutionTimeframeLabel(value, effectiveTimeframe)}
      </p>
    </div>
  );
}
