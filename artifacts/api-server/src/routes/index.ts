import { Router, type IRouter } from "express";
import healthRouter from "./health";
import tradingRouter from "./trading";
import portfolioRouter from "./portfolio";
import marketRouter from "./market";

const router: IRouter = Router();

router.use(healthRouter);
router.use("/trading", tradingRouter);
router.use("/portfolio", portfolioRouter);
router.use("/market", marketRouter);

export default router;
