
import re
import secrets
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.core.config import settings


def _is_allowed_write(method: str, path: str) -> bool:
    """Allow only assistant conversation operations in production."""
    if method == "POST" and path == "/assistant/chat":
        return True

    if method == "DELETE" and re.fullmatch(
        r"/assistant/conversations/\d+", path
    ):
        return True

    return False


async def demo_security_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Protect production API access and enforce demo read-only rules."""
    if settings.APP_ENV.strip().lower() != "production":
        return await call_next(request)

    # CORS preflight requests must reach the CORS middleware.
    if request.method == "OPTIONS":
        return await call_next(request)

    # Keep health checks publicly accessible under the Vercel function prefix.
    health_path = request.url.path.removeprefix("/fastapi")
    if request.method == "GET" and health_path == "/health":
        return await call_next(request)

    token = settings.DEMO_API_TOKEN
    if not token:
        return JSONResponse(
            status_code=503,
            content={"detail": "API security is not configured."},
        )

    authorization = request.headers.get("Authorization", "")
    scheme, separator, supplied_token = authorization.partition(" ")

    if (
        not separator
        or scheme.lower() != "bearer"
        or not supplied_token
        or not secrets.compare_digest(supplied_token, token)
    ):
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={"detail": "Authentication required."},
        )

    if request.method != "GET" and not _is_allowed_write(
        request.method, request.url.path
    ):
        return JSONResponse(
            status_code=403,
            content={"detail": "This demo API is read-only."},
        )

    return await call_next(request)
