import { Router } from "express";
import { db } from "@workspace/db";
import { agentConfigTable } from "@workspace/db";

const router = Router();

async function getCoinbaseCredentials() {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const c = configs[0];
  if (!c?.coinbaseApiKey || !c?.coinbaseApiSecret) return null;
  return { apiKey: c.coinbaseApiKey, apiSecret: c.coinbaseApiSecret };
}

// POST /api/funds/withdraw
router.post("/withdraw", async (req, res) => {
  const { amount, mode, address } = req.body as { amount: number; mode: "live" | "paper"; address?: string };

  if (!amount || amount <= 0) {
    return res.status(400).json({ error: "Invalid amount" });
  }

  if (mode === "paper") {
    return res.json({
      success: true,
      mode: "paper",
      amount,
      message: `Paper withdrawal of $${amount.toFixed(2)} recorded. No real funds were moved.`,
      transactionId: `PAPER-W-${Date.now()}`,
    });
  }

  const creds = await getCoinbaseCredentials();
  if (!creds) {
    return res.json({
      success: false,
      mode: "live",
      requiresCoinbase: true,
      message: "Coinbase API credentials not configured. Add your API Key and Secret in Configuration to enable live withdrawals.",
    });
  }

  // Coinbase Advanced Trade API — withdraw funds
  // This stub demonstrates the authenticated request pattern.
  // Full Coinbase REST integration requires the cb-advanced-trade SDK or direct API calls with HMAC signing.
  return res.json({
    success: false,
    mode: "live",
    requiresCoinbase: true,
    message: "Coinbase credentials are saved. Full withdrawal execution via Coinbase Advanced Trade API coming soon.",
    transactionId: null,
  });
});

// POST /api/funds/send
router.post("/send", async (req, res) => {
  const { amount, mode, toAddress, asset } = req.body as { amount: number; mode: "live" | "paper"; toAddress?: string; asset?: string };

  if (!amount || amount <= 0) {
    return res.status(400).json({ error: "Invalid amount" });
  }

  if (mode === "paper") {
    return res.json({
      success: true,
      mode: "paper",
      amount,
      toAddress: toAddress || "simulated-address",
      asset: asset || "USD",
      message: `Paper transfer of $${amount.toFixed(2)} ${asset || "USD"} recorded. No real funds were moved.`,
      transactionId: `PAPER-S-${Date.now()}`,
    });
  }

  const creds = await getCoinbaseCredentials();
  if (!creds) {
    return res.json({
      success: false,
      mode: "live",
      requiresCoinbase: true,
      message: "Coinbase API credentials not configured. Add your API Key and Secret in Configuration to enable live transfers.",
    });
  }

  return res.json({
    success: false,
    mode: "live",
    requiresCoinbase: true,
    message: "Coinbase credentials are saved. Full send/transfer execution via Coinbase Advanced Trade API coming soon.",
    transactionId: null,
  });
});

export default router;
