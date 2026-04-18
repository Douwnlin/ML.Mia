"use client";

import { useCallback, useEffect, useRef, useState } from "react";

type DeferredPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
};

function DownloadIcon() {
  return (
    <svg
      width={20}
      height={20}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="text-white"
      aria-hidden
    >
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg
      width={20}
      height={20}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="text-emerald-400"
      aria-hidden
    >
      <polyline points="20 6 9 17 4 12" />
    </svg>
  );
}

const BTN =
  "flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#121826] text-white transition-colors hover:bg-[#1b2438] active:scale-95";

const PRIMARY_BTN =
  "flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-3 py-2.5 text-sm font-medium text-white transition-colors hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-50";

const SECONDARY_BTN =
  "flex w-full items-center justify-center rounded-lg border border-[#2a3a5c] bg-[#121826] px-3 py-2 text-xs font-medium text-gray-200 transition-colors hover:bg-[#1b2438]";

export default function InstallButton() {
  const [promptEvent, setPromptEvent] = useState<DeferredPromptEvent | null>(null);
  const [installed, setInstalled] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [copyDone, setCopyDone] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const guideRef = useRef<HTMLDivElement | null>(null);

  const ios =
    typeof navigator !== "undefined" && /iPad|iPhone|iPod/.test(navigator.userAgent);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    if (window.matchMedia("(display-mode: standalone)").matches) {
      setInstalled(true);
      return;
    }

    const handleBeforeInstallPrompt = (event: Event) => {
      event.preventDefault();
      setPromptEvent(event as DeferredPromptEvent);
    };
    const handleInstalled = () => {
      setInstalled(true);
      setPromptEvent(null);
      setShowHelp(false);
    };

    window.addEventListener("beforeinstallprompt", handleBeforeInstallPrompt);
    window.addEventListener("appinstalled", handleInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", handleBeforeInstallPrompt);
      window.removeEventListener("appinstalled", handleInstalled);
    };
  }, []);

  useEffect(() => {
    if (!showHelp) {
      return;
    }
    const onDoc = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setShowHelp(false);
      }
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [showHelp]);

  const runNativeInstall = async () => {
    if (!promptEvent) {
      return;
    }
    await promptEvent.prompt();
    await promptEvent.userChoice;
    setPromptEvent(null);
  };

  const onToolbarClick = () => {
    if (installed) {
      return;
    }
    if (promptEvent) {
      void runNativeInstall();
      return;
    }
    setShowHelp((prev) => !prev);
  };

  const copyLinkForPhone = useCallback(async () => {
    if (typeof window === "undefined") {
      return;
    }
    const url = window.location.href;
    try {
      await navigator.clipboard.writeText(url);
      setCopyDone(true);
      window.setTimeout(() => setCopyDone(false), 2000);
    } catch {
      try {
        const ta = document.createElement("textarea");
        ta.value = url;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        setCopyDone(true);
        window.setTimeout(() => setCopyDone(false), 2000);
      } catch {
        /* ignore */
      }
    }
  }, []);

  const openLanGuide = useCallback(() => {
    guideRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, []);

  const onPrimaryInstallClick = useCallback(async () => {
    if (promptEvent) {
      await promptEvent.prompt();
      await promptEvent.userChoice;
      setPromptEvent(null);
      return;
    }
    openLanGuide();
  }, [promptEvent, openLanGuide]);

  if (installed) {
    return (
      <div className="relative" ref={wrapRef}>
        <button type="button" disabled aria-label="Mia is installed" className={`${BTN} cursor-default opacity-90`}>
          <CheckIcon />
        </button>
      </div>
    );
  }

  const pageHost =
    typeof window !== "undefined" ? window.location.hostname : "";
  const isLoopbackHost = pageHost === "localhost" || pageHost === "127.0.0.1";

  return (
    <div className="relative" ref={wrapRef}>
      <button
        type="button"
        onClick={onToolbarClick}
        aria-label={promptEvent ? "Install Mia app" : "Install Mia — open instructions"}
        aria-expanded={showHelp}
        className={BTN}
      >
        <DownloadIcon />
      </button>
      {showHelp ? (
        <div className="absolute left-0 top-11 z-50 w-[min(24rem,calc(100vw-2rem))] max-h-[min(32rem,70vh)] overflow-y-auto rounded-lg border border-[#1f2b45] bg-[#0B0F1A] p-3 text-left text-xs text-gray-200 shadow-xl shadow-black/50">
          <p className="mb-1.5 font-semibold text-white">Install Mia</p>
          <p className="mb-3 text-[13px] leading-relaxed text-gray-300">
            {ios
              ? "Press the button below for steps to add Mia to your Home Screen."
              : "Press the button below to download app."}
          </p>

          {ios ? (
            <p className="mb-3 rounded-md bg-[#121826] p-2 leading-relaxed text-gray-200">
              In <span className="text-white">Safari</span>: tap <span className="text-white">Share</span>, then{" "}
              <span className="text-white">Add to Home Screen</span>.
            </p>
          ) : (
            <>
              <div className="mb-3 flex flex-col gap-2">
                <button type="button" className={PRIMARY_BTN} onClick={() => void onPrimaryInstallClick()}>
                  <DownloadIcon />
                  Install app
                </button>
                {!promptEvent ? (
                  <p className="text-[11px] leading-snug text-gray-500">
                    If the browser does not show an install dialog, use the guide below — or Chrome’s menu (
                    <span className="text-gray-400">⋮</span>) → <span className="text-gray-300">Install app</span> /{" "}
                    <span className="text-gray-300">Add to Home screen</span>.
                  </p>
                ) : null}
                <button type="button" className={SECONDARY_BTN} onClick={copyLinkForPhone}>
                  {copyDone ? "Link copied" : "Copy link for your phone"}
                </button>
              </div>

              <div ref={guideRef} className="mt-1 border-t border-[#1f2b45] pt-3">
                <p className="mb-2 font-medium text-gray-100">Android &amp; remote access</p>
                <ol className="list-decimal space-y-2 pl-4 text-[11px] leading-relaxed text-gray-400">
                  <li>
                    Connect your phone to the <span className="text-gray-300">same Wi‑Fi</span> as the computer running
                    Mia.
                  </li>
                  <li>
                    On the PC, run the web app so it listens on the LAN (e.g.{" "}
                    <code className="rounded bg-[#121826] px-1 text-gray-200">next dev -H 0.0.0.0 -p 3000</code>
                    ). Allow <span className="text-gray-300">TCP 3000</span> (and <span className="text-gray-300">8000</span>{" "}
                    for the API) in the firewall if prompted.
                  </li>
                  <li>
                    On your phone, open <span className="text-gray-300">Chrome</span>. Do{" "}
                    <span className="text-gray-300">not</span> use <code className="text-gray-200">localhost</code> in
                    the address bar — that refers to the phone itself. Use your PC’s LAN address, e.g.{" "}
                    <code className="whitespace-nowrap rounded bg-[#121826] px-1 text-gray-200">
                      http://192.168.x.x:3000
                    </code>
                    .
                  </li>
                  <li>
                    This app remaps API and WebSocket URLs to the <span className="text-gray-300">same hostname</span> as
                    this page when you open Mia via a LAN IP (instead of{" "}
                    <code className="text-gray-200">localhost</code> in <code className="text-gray-200">.env</code>), so
                    requests still reach your backend on <span className="text-gray-300">:8000</span>.
                  </li>
                  <li>
                    <span className="text-gray-300">Install on Android:</span> Chrome menu (<span className="text-gray-400">⋮</span>) →{" "}
                    <span className="text-gray-300">Install app</span> or{" "}
                    <span className="text-gray-300">Add to Home screen</span> (wording varies by version).
                  </li>
                </ol>
                {isLoopbackHost ? (
                  <p className="mt-2 rounded-md bg-amber-950/40 p-2 text-[11px] text-amber-100/90">
                    You’re on <span className="font-mono text-amber-50">{pageHost}</span>. To use Mia from a phone, open
                    the copied link using your computer’s LAN IP and port instead.
                  </p>
                ) : (
                  <p className="mt-2 text-[11px] text-gray-500">
                    Current origin: <span className="font-mono text-gray-400">{typeof window !== "undefined" ? window.location.origin : ""}</span>
                  </p>
                )}
                <button type="button" className={`${SECONDARY_BTN} mt-2`} onClick={openLanGuide}>
                  Jump to this guide
                </button>
              </div>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
