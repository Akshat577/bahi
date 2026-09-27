from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import CORS_ORIGINS
from .db import Base, engine
from .routers import audit, auth, business, expenses, invoices, items, parties, payments, reports

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Bahi API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api")
for module in (auth, business, parties, items, invoices, payments, expenses, reports, audit):
    api.include_router(module.router)


@api.get("/health", tags=["meta"])
def health():
    return {"ok": True}


app.include_router(api)
