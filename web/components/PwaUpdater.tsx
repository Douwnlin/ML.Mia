"use client";

import { useEffect } from "react";

/**
 * Stale service workers + Cache Storage (from older next-pwa / Workbox builds) are the usual cause of
 * “only sidebar icons, rest is empty / no styled dashboard” — the document loads but CSS chunks are wrong or missing.
 * We unregister SW, clear caches once, then reload once if we had to fix something.
 */
export default function PwaUpdater() {
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    // In dev, nuking all Cache Storage breaks Next.js chunk loading → blank dashboard / dead UI.
    if (process.env.NODE_ENV === "development") {
      return;
    }

    const schedule =
      typeof requestIdleCallback !== "undefined"
        ? (cb: () => void) => requestIdleCallback(() => cb(), { timeout: 4000 })
        : (cb: () => void) => window.setTimeout(cb, 1);

    const run = async () => {
      try {
        let unregisteredSw = false;
        if ("serviceWorker" in navigator) {
          const regs = await navigator.serviceWorker.getRegistrations();
          unregisteredSw = regs.length > 0;
          await Promise.all(regs.map((r) => r.unregister()));
        }
        if ("caches" in window) {
          const keys = await caches.keys();
          await Promise.all(keys.map((k) => caches.delete(k)));
        }
        const alreadyReloaded = sessionStorage.getItem("mia-sw-recovery-reload") === "1";
        // Reload only when we removed a SW (avoids loops if Cache Storage repopulates immediately).
        if (unregisteredSw && !alreadyReloaded) {
          sessionStorage.setItem("mia-sw-recovery-reload", "1");
          window.location.reload();
        }
      } catch {
        /* ignore */
      }
    };

    schedule(() => void run());
  }, []);

  return null;
}
