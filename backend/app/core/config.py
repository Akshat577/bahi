"""All configuration, read once from the environment (and `.env` locally) into one `Settings` object.

Read config through `settings.X`, never `os.getenv` scattered through the code: one place documents every
variable, and tests override a value with `monkeypatch.setattr(settings, "X", ...)`. Modules read
`settings.X` when they run rather than copying it at import, so such an override takes effect.
"""

from functools import lru_cache
from typing import Annotated

from dotenv import load_dotenv
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Also into os.environ, for the tools that read it themselves (Alembic, the seed script).
load_dotenv()

PASSWORD_MIN_LENGTH = 8
DEV_SECRET = "dev-only-secret-not-for-production-0123456789"
GEMINI_DEFAULT = (
    "gemini-2.5-flash,gemini-3.8-flash,gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-flash-latest"
)


def _split(value: object) -> object:
    """Comma-separated env values ("a,b") into a list."""
    return [v.strip() for v in value.split(",") if v.strip()] if isinstance(value, str) else value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    # "production" turns on the safety checks below and hides the API docs. The Docker image sets it.
    APP_ENV: str = "development"
    # Signs login tokens: anyone who knows it can log in as anyone. Production refuses to start without one.
    SECRET_KEY: str = ""
    TOKEN_TTL_HOURS: int = 72
    DATABASE_URL: str = "sqlite:///./bahi.db"
    # Brute-force and abuse limits on login, sign-up and paid lookups. Tests switch them off with "off".
    RATE_LIMITS: str = "on"
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    # Built frontend (frontend/dist). When set, the API also serves the web app, so one URL runs everything.
    FRONTEND_DIST: str = ""
    # Public address of the web app, used in emailed links. Defaults to Render's URL, else the first CORS origin.
    APP_URL: str = ""
    RENDER: str = ""
    RENDER_EXTERNAL_URL: str = ""

    # AI (bank statement reading and categorisation). Without credentials it falls back to rules. Either an API
    # key (Google AI Studio; use a billed project for real data), or Vertex AI with a service account
    # (GEMINI_BACKEND=vertex, GOOGLE_APPLICATION_CREDENTIALS, GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION).
    GEMINI_BACKEND: str = "api_key"
    GEMINI_API_KEY: str = ""
    GOOGLE_CLOUD_PROJECT: str = ""
    GOOGLE_CLOUD_LOCATION: str = "asia-south1"
    # Tried in order: a model that's retired for the key or overloaded falls through to the next.
    GEMINI_MODELS: Annotated[list[str], NoDecode] = Field(default=_split(GEMINI_DEFAULT), alias="GEMINI_MODEL")

    # GSTIN lookup (gstinapi.in, free tier: 100 lookups). Without a key, only what's derivable offline is filled.
    GSTIN_API_KEY: str = ""
    GSTIN_API_URL: str = "https://www.gstinapi.in/v1/gstin/"

    # "Continue with Google": an OAuth client ID (Google Cloud Console → Credentials → Web application).
    GOOGLE_CLIENT_ID: str = ""
    # Password reset and address confirmation emails via Brevo. Without these, links go to the server log.
    BREVO_API_KEY: str = ""
    MAIL_FROM: str = ""
    MAIL_FROM_NAME: str = "Bahi"

    # Background jobs (app/worker.py). Empty: jobs run inside the web process. Set (e.g. redis://host:6379/0):
    # jobs go through a Redis queue to a separate `taskiq worker` process.
    REDIS_URL: str = ""
    LOG_LEVEL: str = "INFO"

    _split_lists = field_validator("CORS_ORIGINS", "GEMINI_MODELS", mode="before")(_split)

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def rate_limits_on(self) -> bool:
        return self.RATE_LIMITS != "off"

    @model_validator(mode="after")
    def _check(self) -> "Settings":
        if self.is_production and len(self.SECRET_KEY) < 32:
            raise ValueError(
                "SECRET_KEY must be set to 32+ random characters in production "
                "(e.g. python -c 'import secrets; print(secrets.token_urlsafe(48))')"
            )
        self.SECRET_KEY = self.SECRET_KEY or DEV_SECRET
        self.APP_URL = (self.APP_URL or self.RENDER_EXTERNAL_URL or self.CORS_ORIGINS[0]).rstrip("/")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
