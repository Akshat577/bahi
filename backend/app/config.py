import os

from dotenv import load_dotenv

load_dotenv()

# "production" turns on the safety checks below and hides the API docs. The Docker image sets it.
APP_ENV = os.getenv("APP_ENV", "development")
IS_PRODUCTION = APP_ENV == "production"

# Signs login tokens: anyone who knows it can log in as anyone. Production refuses to start without a real one.
SECRET_KEY = os.getenv("SECRET_KEY", "")
if IS_PRODUCTION and len(SECRET_KEY) < 32:
    raise RuntimeError(
        "SECRET_KEY must be set to 32+ random characters in production "
        "(e.g. python -c 'import secrets; print(secrets.token_urlsafe(48))')"
    )
SECRET_KEY = SECRET_KEY or "dev-only-secret-not-for-production-0123456789"

# Brute-force and abuse limits on login, sign-up and paid lookups. Tests switch them off.
RATE_LIMITS = os.getenv("RATE_LIMITS", "on") != "off"
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./bahi.db")
TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "72"))
# AI features (bank statement reading and categorisation). Without credentials they fall back to rules.
# Either an API key (Google AI Studio; use a billed project for real data: free-tier prompts may be used
# to improve Google's models), or Vertex AI with a service account (GEMINI_BACKEND=vertex, credentials via
# GOOGLE_APPLICATION_CREDENTIALS=/path/key.json, GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION e.g. asia-south1).
GEMINI_BACKEND = os.getenv("GEMINI_BACKEND", "api_key")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GOOGLE_CLOUD_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")
GOOGLE_CLOUD_LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "asia-south1")
# Tried in order. A model that's retired for the key or overloaded falls through to the next one.
GEMINI_MODELS = [
    m.strip()
    for m in os.getenv(
        "GEMINI_MODEL",
        "gemini-2.5-flash,gemini-3.8-flash,gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-flash-latest",
    ).split(",")
    if m.strip()
]
# Built frontend (frontend/dist). When set, the API also serves the web app, so one URL runs everything.
FRONTEND_DIST = os.getenv("FRONTEND_DIST", "")
# GSTIN lookup (gstinapi.in, free tier: 100 lookups). Without a key, only details derivable offline are filled.
GSTIN_API_KEY = os.getenv("GSTIN_API_KEY", "")
GSTIN_API_URL = os.getenv("GSTIN_API_URL", "https://www.gstinapi.in/v1/gstin/")
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

# Public address of the web app, used in emailed links. Render sets RENDER_EXTERNAL_URL itself.
APP_URL = (os.getenv("APP_URL") or os.getenv("RENDER_EXTERNAL_URL") or CORS_ORIGINS[0]).rstrip("/")
PASSWORD_MIN_LENGTH = 8
# "Continue with Google": an OAuth client ID (Google Cloud Console → Credentials → Web application).
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
# Email for password resets and address verification, via Brevo (free: 300/day). Without a key, links are
# only written to the server log, which is enough for local development.
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
MAIL_FROM = os.getenv("MAIL_FROM", "")
MAIL_FROM_NAME = os.getenv("MAIL_FROM_NAME", "Bahi")
