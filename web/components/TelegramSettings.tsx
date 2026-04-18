"use client";

import { useState } from "react";

import { apiClient } from "@/lib/apiClient";

export default function TelegramSettings() {
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const test = async () => {
    setMsg(null);
    setErr(null);
    setLoading(true);
    try {
      const res = await apiClient.post<{ message?: string }>("/integrations/telegram/test");
      setMsg(res.data?.message ?? "OK");
    } catch (e: unknown) {
      const detail =
        typeof e === "object" && e !== null && "response" in e
          ? (e as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : null;
      setErr(typeof detail === "string" ? detail : "Request failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-2 text-sm font-medium text-gray-200">Telegram alerts</h2>
      <p className="mb-3 text-xs leading-relaxed text-gray-500">
        Configure the API container with{" "}
        <code className="text-gray-400">TELEGRAM_BOT_TOKEN</code> from @BotFather, plus{" "}
        <code className="text-gray-400">TELEGRAM_CHAT_ID</code> (DM) and/or{" "}
        <code className="text-gray-400">TELEGRAM_CHANNEL_ID</code> (channel id like{" "}
        <code className="text-gray-400">-100…</code>). Add the bot as a <strong>channel admin</strong> with
        post rights. Optional: <code className="text-gray-400">TELEGRAM_FORWARD_LOGS=true</code> to mirror
        WARNING+ log lines to Telegram.
      </p>
      <button
        type="button"
        disabled={loading}
        onClick={() => void test()}
        className="rounded bg-slate-700 px-3 py-2 text-sm text-white transition-[transform,filter] active:scale-[0.98] disabled:opacity-50"
      >
        {loading ? "Sending…" : "Send test message"}
      </button>
      {msg ? <p className="mt-2 text-xs text-green-400">{msg}</p> : null}
      {err ? <p className="mt-2 text-xs text-amber-400">{err}</p> : null}
    </section>
  );
}
