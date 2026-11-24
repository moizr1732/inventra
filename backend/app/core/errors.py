"""Application-wide error handling.

Unexpected errors are logged with full detail on the server and returned to
the client as a generic message, so stack traces and SQL never leak out.

One case is reported specifically: a database whose schema is older than the
code (for example, a migration was not applied). PostgreSQL reports this as an
undefined column (42703) or undefined table (42P01). The client receives an
actionable message; the server log keeps the full error.
"""
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, SQLAlchemyError

logger = logging.getLogger("inventra")

SCHEMA_OUT_OF_DATE_SQLSTATES = {"42703", "42P01"}  # undefined column, undefined table
SCHEMA_OUT_OF_DATE_MESSAGE = (
    "The database schema is out of date. In the backend folder, run: "
    "alembic upgrade head"
)


def is_schema_out_of_date(exc: SQLAlchemyError) -> bool:
    return getattr(getattr(exc, "orig", None), "sqlstate", None) in SCHEMA_OUT_OF_DATE_SQLSTATES


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OperationalError)
    async def database_unavailable(request: Request, exc: OperationalError):
        logger.error("Database unavailable on %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=503,
            content={"detail": "The database is currently unavailable. Please try again shortly."},
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        if is_schema_out_of_date(exc):
            logger.error(
                "Database schema out of date on %s %s: %s",
                request.method, request.url.path, exc.orig,
            )
            return JSONResponse(status_code=503, content={"detail": SCHEMA_OUT_OF_DATE_MESSAGE})
        logger.exception("Database error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "A database error occurred. The change was not saved."},
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected error occurred."},
        )
