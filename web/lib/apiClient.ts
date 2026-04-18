"use client";

import axios, { type AxiosError } from "axios";

import { getBrowserApiBase, getServerApiBase } from "@/lib/apiConfig";

const initialBase =
  typeof window === "undefined" ? getServerApiBase() : getBrowserApiBase();

/** Coinbase/ccxt-backed routes (e.g. GET /markets) often need 15–40s; 10s caused false timeouts + offline UI. */
const DEFAULT_TIMEOUT_MS = Number(process.env.NEXT_PUBLIC_API_TIMEOUT_MS || 60000);

export const apiClient = axios.create({
  baseURL: initialBase,
  timeout: Number.isFinite(DEFAULT_TIMEOUT_MS) && DEFAULT_TIMEOUT_MS > 0 ? DEFAULT_TIMEOUT_MS : 60000,
});

function isNetworkishError(err: unknown): boolean {
  const e = err as AxiosError;
  return !e.response && Boolean(e.request);
}

apiClient.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    config.baseURL = getBrowserApiBase();
  }
  return config;
});

apiClient.interceptors.response.use(
  (res) => res,
  (err: AxiosError) => {
    if (typeof window !== "undefined" && isNetworkishError(err)) {
      window.dispatchEvent(new CustomEvent("mia-api-offline", { detail: { message: err.message } }));
    }
    return Promise.reject(err);
  },
);

/**
 * Safe GET for polling widgets: no throw; tolerates 4xx/5xx and network failures.
 */
export async function safeGetJson<T>(url: string, fallback: T): Promise<T> {
  try {
    const res = await apiClient.get<T>(url, { validateStatus: () => true });
    if (res.status < 200 || res.status >= 400) {
      return fallback;
    }
    return res.data as T;
  } catch {
    return fallback;
  }
}
