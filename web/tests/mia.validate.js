"use strict";

/**
 * End-to-end validation against a running Mia FastAPI backend.
 *
 * Prerequisites: `uvicorn backend.main:app --reload --port 8000` (or equivalent).
 *
 * Env:
 *   MIA_API_BASE   — default http://localhost:8000
 *   MIA_TEST_SYMBOL — default BTC-USD
 */

const WebSocket = require("ws");

const BASE = (process.env.MIA_API_BASE || "http://localhost:8000").replace(/\/$/, "");
const TEST_SYMBOL = (process.env.MIA_TEST_SYMBOL || "BTC-USD").trim();

function httpToWsUrl(httpBase) {
  const u = httpBase.replace(/^http:/, "ws:").replace(/^https:/, "wss:");
  return `${u}/ws`;
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function main() {
  console.log("MIA full system validation\n");
  console.log(`API: ${BASE}`);
  console.log(`Symbol: ${TEST_SYMBOL}\n`);

  const healthRes = await fetch(`${BASE}/health`);
  if (!healthRes.ok) {
    throw new Error(`Backend not reachable (GET /health → ${healthRes.status}). Start the API first.`);
  }
  const health = await healthRes.json();
  if (!health || health.status !== "ok") {
    throw new Error("Unexpected /health body");
  }
  console.log("OK Backend reachable");

  const setAssetRes = await fetch(`${BASE}/set-asset`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ assets: [TEST_SYMBOL] }),
  });
  if (!setAssetRes.ok) {
    throw new Error(`set-asset failed: ${setAssetRes.status} ${await setAssetRes.text()}`);
  }
  console.log("OK Asset set (POST /set-asset)");

  const tfRes = await fetch(`${BASE}/timeframe`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ timeframe: "1m" }),
  });
  if (!tfRes.ok) {
    throw new Error(`timeframe failed: ${tfRes.status} ${await tfRes.text()}`);
  }
  console.log("OK Timeframe set (POST /timeframe)");

  const wsUrl = httpToWsUrl(BASE);
  const ws = new WebSocket(wsUrl);

  let receivedDecision = false;
  let symbolMatches = false;
  let receivedLiveUpdate = false;

  ws.on("unexpected-response", (_req, res) => {
    if (res && res.statusCode === 404) {
      console.error(
        "WebSocket GET /ws returned 404. Install ASGI WebSocket deps: pip install \"uvicorn[standard]\" (see requirements.txt).",
      );
    }
  });

  ws.on("message", (raw) => {
    let data;
    try {
      data = JSON.parse(raw.toString());
    } catch {
      return;
    }
    if (data.type === "decision" && data.data && typeof data.data === "object") {
      receivedDecision = true;
      const sym = String(data.data.symbol || "").replace("/", "-");
      if (sym === TEST_SYMBOL) {
        symbolMatches = true;
      }
    }
    if (data.type === "live_update") {
      receivedLiveUpdate = true;
    }
  });

  await new Promise((resolve, reject) => {
    ws.once("open", resolve);
    ws.once("error", (err) => {
      const m = err && err.message ? String(err.message) : String(err);
      if (m.includes("404")) {
        reject(
          new Error(
            'WebSocket /ws failed (HTTP 404). Install: pip install "uvicorn[standard]" (see requirements.txt).',
          ),
        );
        return;
      }
      reject(err);
    });
  });
  console.log("OK WebSocket connected");

  ws.send("ready");
  ws.send(JSON.stringify({ type: "chart", symbol: TEST_SYMBOL }));

  const startRes = await fetch(`${BASE}/trade/start`, { method: "POST" });
  if (!startRes.ok) {
    throw new Error(`trade/start failed: ${startRes.status} ${await startRes.text()}`);
  }
  console.log("OK Live session armed (POST /trade/start)");

  const timeoutMs = Number(process.env.MIA_VALIDATE_TIMEOUT_MS || 45000);
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (receivedDecision && symbolMatches) break;
    await sleep(400);
  }

  if (!receivedDecision) {
    throw new Error("No WebSocket { type: \"decision\" } within timeout (broadcast_loop / build_latest_decision)");
  }
  console.log("OK Decision message received");

  if (!symbolMatches) {
    throw new Error(`Decision symbol mismatch: expected ${TEST_SYMBOL} on data.data.symbol (chart ↔ WS)`);
  }
  console.log("OK Decision symbol matches chart");

  if (receivedLiveUpdate) {
    console.log("OK Live update (state / trades snapshot) received");
  } else {
    console.warn("WARN No live_update in window (optional)");
  }

  const tradesRes = await fetch(`${BASE}/trades`);
  if (!tradesRes.ok) {
    throw new Error(`GET /trades → ${tradesRes.status}`);
  }
  const trades = await tradesRes.json();
  if (!Array.isArray(trades)) {
    throw new Error("GET /trades did not return an array");
  }
  console.log(`OK Trades endpoint (${trades.length} markers)`);

  const stopRes = await fetch(`${BASE}/trade/stop`, { method: "POST" });
  if (!stopRes.ok) {
    throw new Error(`trade/stop failed: ${stopRes.status} ${await stopRes.text()}`);
  }
  console.log("OK Live session stopped (POST /trade/stop)");

  ws.close();
  await sleep(200);

  console.log("\nMIA validation success — pipeline reachable");
}

main().catch((err) => {
  console.error("\nVALIDATION FAILED:", err.message);
  process.exit(1);
});
