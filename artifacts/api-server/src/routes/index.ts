import { Router, type IRouter } from "express";
import healthRouter from "./health";
import tradingRouter from "./trading";
import portfolioRouter from "./portfolio";
import marketRouter from "./market";
import systemRouter from "./system";
import simulatorRouter from "./simulator";
import fundsRouter from "./funds";
import learningRouter from "./learning";

const router: IRouter = Router();

router.use(healthRouter);
router.use("/trading", tradingRouter);
router.use("/portfolio", portfolioRouter);
router.use("/market", marketRouter);
router.use("/system", systemRouter);
router.use("/simulator", simulatorRouter);
router.use("/funds", fundsRouter);
router.use("/learning", learningRouter);

export default router;
