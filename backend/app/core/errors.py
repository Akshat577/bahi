"""Domain errors: what services raise instead of HTTP exceptions.

A service states what went wrong ("not found", "books are locked") and knows nothing about HTTP, so the same
service can run from a route, a background job or a script. One handler, installed in main.py, turns these
into responses. The body is `{"detail": message}`, the same shape FastAPI uses, which the frontend reads.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base for every expected failure. `message` is shown to the user, so write it for them."""

    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class BadRequest(AppError):
    """The request can't be done as asked (invalid combination, wrong state, over a limit)."""

    status_code = 400


class Unauthorized(AppError):
    status_code = 401


class Forbidden(AppError):
    """The user's role doesn't allow this."""

    status_code = 403


class NotFound(AppError):
    """Missing, or belongs to another business (reported the same way, so ids from elsewhere reveal nothing)."""

    status_code = 404


class Conflict(AppError):
    """Clashes with existing data: a duplicate number, an email already in use."""

    status_code = 409


class PayloadTooLarge(AppError):
    status_code = 413


class PeriodLocked(AppError):
    """The date falls inside the locked (filed) period."""

    status_code = 423


class TooManyRequests(AppError):
    status_code = 429


class UpstreamError(AppError):
    """A service we depend on (GST lookup, AI) failed or answered nonsense."""

    status_code = 502


class Unavailable(AppError):
    """A feature that isn't configured on this server, or an outside service that's down."""

    status_code = 503


class InternalError(AppError):
    """A bug caught on purpose (e.g. an export that doesn't balance), with a message worth showing."""

    status_code = 500


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"detail": exc.message}, status_code=exc.status_code)
