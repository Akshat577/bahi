import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import worker
from app.core.config import settings
from app.core.errors import NotFound, install_error_handlers
from app.core.logging import RequestContextMiddleware, configure_logging
from app.db.migrate import run_migrations
from app.db.session import SessionLocal, engine
from app.routers.accounts import router as accounts
from app.routers.audit import router as audit
from app.routers.auth import router as auth
from app.routers.bank import router as bank
from app.routers.business import router as business
from app.routers.clients import router as clients
from app.routers.expenses import router as expenses
from app.routers.gst import router as gst
from app.routers.gstin import router as gstin
from app.routers.invoices import router as invoices
from app.routers.items import router as items
from app.routers.journals import router as journals
from app.routers.parties import router as parties
from app.routers.payments import router as payments
from app.routers.reports import router as reports
from app.routers.tally import router as tally
from app.routers.team import router as team
from app.shared.accounting import backfill

configure_logging()
if engine.dialect.name == "sqlite" and settings.RENDER:
    logging.getLogger("bahi").warning(
        "Running on SQLite inside the container: all data is lost on restart. Set DATABASE_URL to PostgreSQL."
    )
if run_migrations(engine):
    # One-off for databases from before accounting and roles existed: charts, owner memberships, heads.
    with SessionLocal() as _db:
        backfill(_db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await worker.start()  # so routes can queue background tasks
    yield
    await worker.stop()


app = FastAPI(
    lifespan=lifespan,
    title="Bahi API",
    version="0.1.0",
    # The API reference is for developers; don't publish a map of every endpoint in production.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/openapi.json",
)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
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
install_error_handlers(app)
app.include_router(api)


# In production the same server hosts the React app. Unknown paths return index.html so client-side
# routes like /app/banking work on refresh; unknown /api paths stay 404.
if settings.FRONTEND_DIST and Path(settings.FRONTEND_DIST, "index.html").is_file():
    _dist = Path(settings.FRONTEND_DIST).resolve()
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str):
        if path.startswith("api/"):
            raise NotFound("Not found")
        file = (_dist / path).resolve()
        if path and file.is_file() and _dist in file.parents:
            return FileResponse(file)
        return FileResponse(_dist / "index.html")
