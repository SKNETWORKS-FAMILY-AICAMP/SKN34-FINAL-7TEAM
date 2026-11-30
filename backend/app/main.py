from fastapi import FastAPI

from .assistant_turn import router as assistant_router
from .menus import router as menu_router
from .orders import router as order_router

app = FastAPI(title="CAIFE API", version="0.1.0")
app.include_router(assistant_router)
app.include_router(menu_router)
app.include_router(order_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Confirm that the backend is reachable from the kiosk UI."""
    return {"status": "ok", "service": "CAIFE API"}
