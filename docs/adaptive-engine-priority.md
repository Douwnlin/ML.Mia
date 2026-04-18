# Sharpening one weapon (recommendation)

If the goal is an **adaptive engine**, not glued logic, the highest-leverage first step is usually:

## 1 — Dual-model (trend vs mean reversion) online ML

This tightens the loop that matters:

**features → learned confidence → decisions → labeled outcomes**

Polish elsewhere does not fix a weak learning architecture:

- Deployment and TradingView-level UI do not compensate if the model and decision path are wrong.
- Backtests do not help if the **live** path diverges from what you trained and replayed.

## What to do next (order)

1. **Hardened execution** (retries + reconciliation) **in parallel** with anything that touches **live money**. Reliability and capital safety are not “later” work if you trade for real.
2. **Elite UI** and **genetic / search-based strategy evolution** are powerful, but they **layer on top of** a trustworthy core: same engine, same events, versioned state, and a learning loop you can audit.

---

*Internal roadmap note for Mia — align implementation order with this document when planning adaptive ML work.*
