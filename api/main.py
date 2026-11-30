"""FastAPI app for the live layer of SmokeTrace.

Run locally with `uvicorn api.main:app --reload` from the repository root.
Replay and Analysis read static files in web/public/data, so the site still
works while this server sleeps; only Live and the forecast card call it.
"""

from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from api.routers import forecast, interp, live
from api.service import Service
from api.upstream import MissingKey

LOCAL_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173"]


def allowed_origins() -> list[str]:
    """The local Vite servers plus any deployed origins in ALLOWED_ORIGINS (comma separated)."""
    extra = [o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "").split(",")]
    return LOCAL_ORIGINS + [o for o in extra if o and o not in LOCAL_ORIGINS]


def create_app(service: Service | None = None, warm: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = service or Service()
        if warm:
            threading.Thread(target=app.state.service.warm, daemon=True).start()
        yield
        app.state.service.client.close()

    app = FastAPI(title="SmokeTrace API", version="1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=allowed_origins(), allow_methods=["GET"])

    @app.exception_handler(MissingKey)
    def missing_key(request: Request, exc: MissingKey):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    app.include_router(live.router)
    app.include_router(forecast.router)
    app.include_router(interp.router)

    @app.get("/health")
    def health(request: Request):
        s = request.app.state.service
        return {"status": "ok", "time_utc": s.now().isoformat(), "models": s.model.names(), "cache": s.cache.status()}

    return app


app = create_app()
