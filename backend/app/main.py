"""Application start, middleware and routers."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.routes import audit, auth, chat, documents, health, incidents, organisation, platform
from app.api.security_middleware import SecurityMiddleware
from app.core.config import get_settings
from app.core.logging_config import configure_logging
from app.core.security import CSRF_HEADER
from app.db.session import get_engine
from app.services.errors import ServiceError

logger = logging.getLogger("sentinel.api")


async def check_database_account() -> None:
    """Refuse to start with an account that could bypass row-level security."""
    async with get_engine().connect() as connection:
        unsafe = await connection.scalar(
            text(
                "SELECT r.rolsuper OR r.rolbypassrls OR EXISTS (SELECT 1 FROM pg_class c"
                " WHERE c.relname = 'users' AND c.relnamespace = 'public'::regnamespace AND c.relowner = r.oid)"
                " FROM pg_roles r WHERE r.rolname = current_user"
            )
        )
    if unsafe:
        raise RuntimeError("DATABASE_URL must use the application account, not an owner or superuser.")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    await check_database_account()
    yield
    await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    docs = {} if not settings.is_production else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="SentinelOps AI API", version="1.0.0", lifespan=lifespan, **docs)

    # The last one added runs first, so CORS headers also reach refused requests.
    app.add_middleware(SecurityMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", CSRF_HEADER],
        expose_headers=["Retry-After", "Content-Disposition"],
    )

    @app.exception_handler(ServiceError)
    async def service_error(_request: Request, error: ServiceError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, error.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        # The rejected value is left out, because it may be a password.
        problems = []
        for item in error.errors():
            where = ".".join(str(part) for part in item["loc"] if part not in ("body", "query", "path"))
            message = item["msg"].removeprefix("Value error, ")
            problems.append(f"{where}: {message}" if where else message)
        return JSONResponse({"detail": "; ".join(problems) or "Invalid request."}, 400)

    for module in (health, auth, documents, chat, incidents, audit, organisation, platform):
        app.include_router(module.router)
    return app


app = create_app()
