import logging
import os
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import CORS_ORIGINS, FRONTEND_DIST, IS_PRODUCTION
from .db import SessionLocal, engine
from .migrate import run_migrations
from .routers import (
    accounts,
    audit,
    auth,
    bank,
    business,
    clients,
    expenses,
    gst,
    gstin,
    invoices,
    items,
    journals,
    parties,
    payments,
    reports,
    tally,
    team,
)
from .services.accounting import backfill

if engine.dialect.name == "sqlite" and os.getenv("RENDER"):
    logging.getLogger("bahi").warning(
        "Running on SQLite inside the container: all data is lost on restart. Set DATABASE_URL to PostgreSQL."
    )
if run_migrations(engine):
    # One-off for databases from before accounting and roles existed: charts, owner memberships, heads.
    with SessionLocal() as _db:
        backfill(_db)

app = FastAPI(
    title="Bahi API",
    version="0.1.0",
    # The API reference is for developers; don't publish a map of every endpoint in production.
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None,
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api")
for module in (
    auth,
    business,
    parties,
    items,
    invoices,
    payments,
    expenses,
    reports,
    audit,
    accounts,
    journals,
    team,
    bank,
    gst,
    gstin,
    tally,
    clients,
):
    api.include_router(module.router)


@api.get("/health", tags=["meta"])
def health():
    return {"ok": True, "database": engine.dialect.name}


api.include_router(reports.public)
app.include_router(api)


# In production the same server hosts the React app. Unknown paths return index.html so client-side
# routes like /app/banking work on refresh; unknown /api paths stay 404.
if FRONTEND_DIST and Path(FRONTEND_DIST, "index.html").is_file():
    _dist = Path(FRONTEND_DIST).resolve()
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        file = (_dist / path).resolve()
        if path and file.is_file() and _dist in file.parents:
            return FileResponse(file)
        return FileResponse(_dist / "index.html")
