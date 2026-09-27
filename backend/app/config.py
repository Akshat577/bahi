import os

from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me-in-production-0123456789")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./bahi.db")
TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "72"))
# AI features (bank statement reading and categorisation). Without a key they fall back to rules.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
# Tried in order. A model that's retired for the key or overloaded falls through to the next one.
GEMINI_MODELS = [m.strip() for m in os.getenv("GEMINI_MODEL", "gemini-2.5-flash,gemini-3.8-flash,gemini-3.5-flash").split(",") if m.strip()]
# Built frontend (frontend/dist). When set, the API also serves the web app, so one URL runs everything.
FRONTEND_DIST = os.getenv("FRONTEND_DIST", "")
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
