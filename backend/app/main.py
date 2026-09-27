from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import CORS_ORIGINS
from .db import Base, SessionLocal, engine
from .migrate import upgrade
from .services.accounting import backfill
from .routers import accounts, audit, auth, bank, gst, business, expenses, invoices, items, journals, parties, payments, reports, team

Base.metadata.create_all(bind=engine)
upgrade(engine)
with SessionLocal() as _db:
    backfill(_db)

app = FastAPI(title="Bahi API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api")
for module in (auth, business, parties, items, invoices, payments, expenses, reports, audit, accounts, journals, team, bank, gst):
    api.include_router(module.router)


@api.get("/health", tags=["meta"])
def health():
    return {"ok": True}


api.include_router(reports.public)
app.include_router(api)
