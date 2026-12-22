"""Loopback-only, on-demand dashboard. Run a single worker for shared caching."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agno_observability_kit.integrations.acessilia import Monitor


ASSETS = Path(__file__).parent / "central_assets"


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
        app.state.monitor = Monitor(
            client, os.getenv("ACESSILIA_CORE_URL", ""), os.getenv("ACESSILIA_TOOLBOX_URL", ""),
            os.getenv("ACESSILIA_OBSERVABILITY_TOKEN", ""),
        )
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")


@app.get("/")
async def dashboard():
    return FileResponse(ASSETS / "index.html", headers={
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'",
    })


@app.get("/api/snapshot")
async def snapshot():
    data = await app.state.monitor.snapshot()
    return JSONResponse(data, headers={"Cache-Control": "no-store"})
