import { Router } from "express";
import { db } from "@workspace/db";
import { agentConfigTable, tradesTable, securedEarningsTable, positionsTable } from "@workspace/db";
import { eq } from "drizzle-orm";
import { getCurrentPrice } from "../lib/trading-engine.js";

const router = Router();

const PAPER_INITIAL_CASH = 10 / 0.79;

async function adjustPaperCash(delta: number) {
  const configs = await db.select().from(agentConfigTable).limit(1);
  if (configs.length === 0) {
    await db.insert(agentConfigTable).values({ paperCashAdjustment: delta });
    return delta;
  }
  const current = configs[0].paperCashAdjustment ?? 0;
  const next = current + delta;
  await db.update(agentConfigTable)
    .set({ paperCashAdjustment: next, updatedAt: new Date() })
    .where(eq(agentConfigTable.id, configs[0].id));
  return next;
}

async function getAvailablePaperCash(): Promise<number> {
  const trades = await db.select().from(tradesTable).where(eq(tradesTable.mode, "paper"));
  const buyCost = trades.filter(t => t.action === "BUY").reduce((s, t) => s + t.price * t.quantity, 0);
  const sellReceipts = trades.filter(t => t.action === "SELL").reduce((s, t) => s + t.price * t.quantity, 0);
  const earnings = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, "paper"));
  const securedEarnings = earnings.reduce((s, e) => s + e.amount, 0);
  const configs = await db.select().from(agentConfigTable).limit(1);
  const adjustment = configs[0]?.paperCashAdjustment ?? 0;
  return PAPER_INITIAL_CASH + adjustment - buyCost + sellReceipts - securedEarnings;
}

async function getPaperTotalValue(): Promise<number> {
  const cash = await getAvailablePaperCash();
  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, "paper"));
  const positionValue = positions.reduce((s, p) => s + getCurrentPrice(p.symbol) * p.quantity, 0);
  const earnings = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, "paper"));
  const securedEarnings = earnings.reduce((s, e) => s + e.amount, 0);
  return cash + positionValue + securedEarnings;
}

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
    const cash = await getAvailablePaperCash();
    if (amount > cash) {
      return res.status(400).json({
        error: `Insufficient paper cash. Available: $${cash.toFixed(2)}, requested: $${amount.toFixed(2)}.`,
      });
    }
    await adjustPaperCash(-amount);
    const newTotal = await getPaperTotalValue();
    return res.json({
      success: true,
      mode: "paper",
      amount,
      newTotalValue: Math.round(newTotal * 100) / 100,
      message: `Paper withdrawal of $${amount.toFixed(2)} applied. New paper total: $${newTotal.toFixed(2)}.`,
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
    const dest = (toAddress || "").trim().toLowerCase();
    const isPaperTopUp = dest === "" || dest === "paper" || dest === "self" || dest === "paper-total" || dest === "deposit";
    if (isPaperTopUp) {
      await adjustPaperCash(amount);
      const newTotal = await getPaperTotalValue();
      return res.json({
        success: true,
        mode: "paper",
        amount,
        toAddress: "paper-total",
        asset: asset || "USD",
        newTotalValue: Math.round(newTotal * 100) / 100,
        message: `Deposited $${amount.toFixed(2)} into paper total. New paper total: $${newTotal.toFixed(2)}.`,
        transactionId: `PAPER-DEP-${Date.now()}`,
      });
    }
    const cash = await getAvailablePaperCash();
    if (amount > cash) {
      return res.status(400).json({
        error: `Insufficient paper cash. Available: $${cash.toFixed(2)}, requested: $${amount.toFixed(2)}.`,
      });
    }
    await adjustPaperCash(-amount);
    const newTotal = await getPaperTotalValue();
    return res.json({
      success: true,
      mode: "paper",
      amount,
      toAddress,
      asset: asset || "USD",
      newTotalValue: Math.round(newTotal * 100) / 100,
      message: `Paper transfer of $${amount.toFixed(2)} ${asset || "USD"} sent to ${toAddress}. New paper total: $${newTotal.toFixed(2)}.`,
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
