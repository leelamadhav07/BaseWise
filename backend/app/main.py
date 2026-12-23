from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import (
    get_cors_origins,
    is_production,
    sanitize_log_message,
    settings,
    validate_startup_security,
)
from app.routers.auth import router as auth_router
from app.routers.database import router as database_router
from app.routers.health import router as health_router
from app.routers.history import router as history_router
from app.routers.integrations import router as integrations_router
from app.routers.oauth import router as oauth_router
from app.routers.query import router as query_router
from app.routers.schema import router as schema_router

try:
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
except ImportError:  # pragma: no cover
    ProxyHeadersMiddleware = None  # type: ignore[assignment]


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_startup_security()
    yield


def create_app() -> FastAPI:
    prod = is_production()
    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        lifespan=lifespan,
        docs_url=None if prod else "/docs",
        redoc_url=None if prod else "/redoc",
        openapi_url=None if prod else "/openapi.json",
    )

    if ProxyHeadersMiddleware is not None:
        application.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")

    application.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @application.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

        if not prod and request.url.path in {"/docs", "/redoc", "/docs/oauth2-redirect"}:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self' https://cdn.jsdelivr.net; "
                "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "img-src 'self' data: https://fastapi.tiangolo.com; "
                "frame-ancestors 'none'"
            )
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; frame-ancestors 'none'"
            )

        if prod:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response

    @application.exception_handler(Exception)
    async def global_exception_handler(_request: Request, exc: Exception):
        logger.error("Unhandled application error: %s", sanitize_log_message(repr(exc)))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error."},
        )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(oauth_router)
    application.include_router(integrations_router)
    application.include_router(schema_router)
    application.include_router(database_router)
    application.include_router(query_router)
    application.include_router(history_router)
    return application


app = create_app()
