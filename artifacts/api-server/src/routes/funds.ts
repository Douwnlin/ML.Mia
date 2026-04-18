import { Router } from "express";

const router = Router();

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

  return res.json({
    success: false,
    mode: "live",
    requiresCoinbase: true,
    message: "Coinbase integration required to withdraw real funds. Please connect your Coinbase account in Configuration.",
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

  return res.json({
    success: false,
    mode: "live",
    requiresCoinbase: true,
    message: "Coinbase integration required to send real funds. Please connect your Coinbase account in Configuration.",
  });
});

export default router;
