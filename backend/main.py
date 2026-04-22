import asyncio
import logging
import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from api.routes.brain import router as brain_router
from api.routes.cockpit_config import router as cockpit_config_router
from api.routes.external import router as external_router
from api.routes.learning import router as learning_router
from api.routes.metrics import router as metrics_router
from api.routes.orders import router as orders_router
from api.routes.sim import router as sim_router
from api.routes.trading_control import router as trading_control_router
from api.services.realtime import live_state_stream
from backend.api.routes import router
from backend.simulation_worker import start_simulation_worker
from backend.stream import stream_prices
from backend.ws import broadcast_loop, websocket_endpoint
from core.auto_healing import run_auto_healing
from core.persistence import init_db

logger = logging.getLogger("uvicorn.error")


def _mia_api_only() -> bool:
    """Cloud / public API: serve HTTP (e.g. /api/external/decision) without sim, WS feeds, or auto-heal."""
    return os.getenv("MIA_API_ONLY", "").strip().lower() in ("1", "true", "yes")


app = FastAPI(title="Mia API")
init_db()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# New product-facing backend template routes.
app.include_router(router)
app.include_router(external_router)
app.include_router(brain_router)
app.include_router(learning_router)
app.include_router(cockpit_config_router)
app.include_router(trading_control_router)

# Sim / metrics / orders for local Docker stack and integrations.
app.include_router(sim_router, prefix="/sim", tags=["sim"])
app.include_router(metrics_router, tags=["metrics"])
app.include_router(orders_router, tags=["orders"])


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "Mia API running"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        async for payload in live_state_stream():
            await websocket.send_json(payload)
    except WebSocketDisconnect:
        return


app.websocket("/ws")(websocket_endpoint)

_broadcast_task: asyncio.Task | None = None
_price_stream_task: asyncio.Task | None = None
_auto_heal_task: asyncio.Task | None = None


async def _auto_heal_loop() -> None:
    while True:
        try:
            await asyncio.sleep(30.0)
            run_auto_healing()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("auto_healing tick failed: %s", exc)


@app.on_event("startup")
async def startup() -> None:
    global _broadcast_task, _price_stream_task, _auto_heal_task
    if _mia_api_only():
        logger.info(
            "MIA_API_ONLY: skipping simulation worker, broadcast, price stream, and auto-heal "
            "(stateless HTTP API mode)"
        )
        return
    start_simulation_worker()
    _broadcast_task = asyncio.create_task(broadcast_loop())
    _price_stream_task = asyncio.create_task(stream_prices())
    _auto_heal_task = asyncio.create_task(_auto_heal_loop())
    logger.info("FastAPI startup: WS broadcast + price stream + auto-heal tasks created")


@app.on_event("shutdown")
async def shutdown() -> None:
    if _broadcast_task:
        _broadcast_task.cancel()
    if _price_stream_task:
        _price_stream_task.cancel()
    if _auto_heal_task:
        _auto_heal_task.cancel()
