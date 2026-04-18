import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from api.routes.metrics import router as metrics_router
from api.routes.orders import router as orders_router
from api.routes.sim import router as sim_router
from api.services.realtime import live_state_stream
from backend.api.routes import router as core_api_router
from backend.simulation_worker import start_simulation_worker
from core.persistence import init_db

logger = logging.getLogger("uvicorn.error")

app = FastAPI(title="Mia API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

init_db()

# Same product routes as `backend.main` (status, portfolio, runtime-health, etc.).
app.include_router(core_api_router)


@app.on_event("startup")
async def _startup() -> None:
    start_simulation_worker()
    logger.info("api.main: simulation worker armed")


app.include_router(sim_router, prefix="/sim", tags=["sim"])
app.include_router(metrics_router, tags=["metrics"])
app.include_router(orders_router, tags=["orders"])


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
