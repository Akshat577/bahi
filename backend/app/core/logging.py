"""Logging with a request id on every line.

Each request gets an id (reused from an incoming X-Request-ID when it looks safe, else a new one). It's sent
back in the X-Request-ID response header and added to every log line written while handling the request,
including lines from services running in worker threads, so one request's story can be pulled out of a busy
log. Production writes one JSON object per line, which log tools can search; development writes plain text.
"""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar

from app.core.config import settings

request_id: ContextVar[str] = ContextVar("request_id", default="-")
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
log = logging.getLogger("bahi.http")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging() -> None:
    """Send the app's logs (the `bahi` loggers) to stderr, once."""
    root = logging.getLogger("bahi")
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.addFilter(_RequestIdFilter())
    if settings.is_production:
        handler.setFormatter(_JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"))
    root.addHandler(handler)
    root.setLevel(settings.LOG_LEVEL)
    root.propagate = False


class RequestContextMiddleware:
    """Plain ASGI middleware (not BaseHTTPMiddleware), so streamed downloads aren't buffered."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex[:12]
        token = request_id.set(rid)
        start = time.perf_counter()
        status = 500

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [*message.get("headers", []), (b"x-request-id", rid.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            path = scope["path"]
            if path.startswith("/api/") and path != "/api/health":
                ms = round((time.perf_counter() - start) * 1000)
                log.info(
                    "%s %s %s %sms",
                    scope["method"],
                    path,
                    status,
                    ms,
                    extra={"fields": {"method": scope["method"], "path": path, "status": status, "ms": ms}},
                )
            request_id.reset(token)
