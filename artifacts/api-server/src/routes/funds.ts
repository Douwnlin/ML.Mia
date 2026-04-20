import { Router } from "express";
import { db } from "@workspace/db";
import { agentConfigTable, tradesTable, securedEarningsTable, positionsTable } from "@workspace/db";
import { eq } from "drizzle-orm";
import { getCurrentPrice } from "../lib/trading-engine.js";
import { gbpToUsd } from "../lib/fx.js";

const router = Router();

// Paper-mode starting capital is fixed at exactly £100.
const PAPER_INITIAL_GBP = 100;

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
  const initialCash = await gbpToUsd(PAPER_INITIAL_GBP);
  return initialCash + adjustment - buyCost + sellReceipts - securedEarnings;
}

async function getPaperTotalValue(): Promise<number> {
  const cash = await getAvailablePaperCash();
  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, "paper"));
  const positionValue = positions.reduce((s, p) => s + getCurrentPrice(p.symbol) * p.quantity, 0);
  const earnings = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, "paper"));
  const securedEarnings = earnings.reduce((s, e) => s + e.amount, 0);
  return cash + positionValue + securedEarnings;
}

async function getSecuredEarnings(mode: "live" | "paper"): Promise<number> {
  const earnings = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, mode));
  return earnings.reduce((s, e) => s + e.amount, 0);
}

async function getCoinbaseCredentials() {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const c = configs[0];
  if (!c?.coinbaseApiKey || !c?.coinbaseApiSecret) return null;
  return { apiKey: c.coinbaseApiKey, apiSecret: c.coinbaseApiSecret };
}

// POST /api/funds/withdraw
router.post("/withdraw", async (req, res) => {
  const { amount, mode, source } = req.body as {
    amount: number;
    mode: "live" | "paper";
    source?: "total" | "secured";
  };
  const fromSource: "total" | "secured" = source === "total" ? "total" : "secured";

  if (!amount || amount <= 0) {
    return res.status(400).json({ error: "Invalid amount" });
  }

  if (mode === "paper") {
    if (fromSource === "secured") {
      const secured = await getSecuredEarnings("paper");
      let withdrawAmount = amount;
      if (withdrawAmount > secured) {
        if (withdrawAmount - secured <= 0.05) {
          withdrawAmount = secured;
        } else {
          return res.status(400).json({
            error: `Insufficient secured earnings. Available: $${secured.toFixed(2)}, requested: $${amount.toFixed(2)}.`,
          });
        }
      }
      await db.insert(securedEarningsTable).values({
        mode: "paper",
        amount: -withdrawAmount,
        symbol: "WITHDRAW",
        source: "withdrawal",
        tradeId: null,
      });
      await adjustPaperCash(-withdrawAmount);
      const newTotal = await getPaperTotalValue();
      const newSecured = await getSecuredEarnings("paper");
      return res.json({
        success: true,
        mode: "paper",
        source: "secured",
        amount: withdrawAmount,
        newTotalValue: Math.round(newTotal * 100) / 100,
        newSecuredEarnings: Math.round(newSecured * 100) / 100,
        message: `Withdrew $${withdrawAmount.toFixed(2)} from paper secured earnings. Locked profits now $${newSecured.toFixed(2)}; paper total $${newTotal.toFixed(2)}.`,
        transactionId: `PAPER-W-${Date.now()}`,
      });
    }
    // source === "total" — deduct from trading cash (original behavior)
    const cash = await getAvailablePaperCash();
    let withdrawAmount = amount;
    if (withdrawAmount > cash) {
      if (withdrawAmount - cash <= 0.05) {
        withdrawAmount = cash;
      } else {
        return res.status(400).json({
          error: `Insufficient paper cash. Available: $${cash.toFixed(2)}, requested: $${amount.toFixed(2)}.`,
        });
      }
    }
    await adjustPaperCash(-withdrawAmount);
    const newTotal = await getPaperTotalValue();
    return res.json({
      success: true,
      mode: "paper",
      source: "total",
      amount: withdrawAmount,
      newTotalValue: Math.round(newTotal * 100) / 100,
      message: `Withdrew $${withdrawAmount.toFixed(2)} from paper total. New paper total: $${newTotal.toFixed(2)}.`,
      transactionId: `PAPER-W-${Date.now()}`,
    });
  }

  // LIVE
  if (fromSource === "secured") {
    const liveSecured = await getSecuredEarnings("live");
    if (amount > liveSecured) {
      return res.status(400).json({
        error: `Insufficient live secured earnings. Available: $${liveSecured.toFixed(2)}, requested: $${amount.toFixed(2)}.`,
      });
    }
  }

  const creds = await getCoinbaseCredentials();
  if (!creds) {
    return res.json({
      success: false,
      mode: "live",
      source: fromSource,
      requiresCoinbase: true,
      message: "Coinbase API credentials not configured. Add your API Key and Secret in Configuration to enable live withdrawals.",
    });
  }

  if (fromSource === "secured") {
    await db.insert(securedEarningsTable).values({
      mode: "live",
      amount: -amount,
      symbol: "WITHDRAW",
      source: "withdrawal",
      tradeId: null,
    });
    const newLiveSecured = await getSecuredEarnings("live");
    return res.json({
      success: true,
      mode: "live",
      source: "secured",
      amount,
      newSecuredEarnings: Math.round(newLiveSecured * 100) / 100,
      requiresCoinbase: true,
      message: `Withdrew $${amount.toFixed(2)} from live secured earnings. Locked profits now $${newLiveSecured.toFixed(2)}. Coinbase send-to-address pending full API integration.`,
      transactionId: `LIVE-W-${Date.now()}`,
    });
  }

  return res.json({
    success: false,
    mode: "live",
    source: "total",
    requiresCoinbase: true,
    message: "Coinbase credentials saved. Live total-value withdrawals via Coinbase Advanced Trade API coming soon.",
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
