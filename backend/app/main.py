"""Twiggy Genie FastAPI application entrypoint with integrated MCP server (/mcp)."""

import json
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings
from app.database import get_db, init_db
from app.mcp.auth import MCPAuthMiddleware
from app.mcp.server import create_mcp_server
from app.routes import admin, auth, cart, chat, dishes, eval as eval_routes, health, orders, owner, restaurants, users, voice
from app.utils.exceptions import AppError

logger = logging.getLogger(__name__)
settings = get_settings()


class _MCPASGIHolder:
    """Thin ASGI wrapper mounted at /mcp that delegates to the active MCP lifespan instance.

    Building a fresh FastMCP session manager inside FastAPI's lifespan ensures both
    single-process uvicorn runs and repeated Pytest TestClient restarts work cleanly.
    """

    def __init__(self) -> None:
        self.app: Optional[ASGIApp] = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.app is None:
            body = json.dumps(
                {"error": "MCP server is not initialized.", "code": "MCP_NOT_READY"}
            ).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 503,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application with mounted /mcp endpoint."""
    mcp_holder = _MCPASGIHolder()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        """Ensure SQLite tables exist and run the Streamable HTTP MCP session manager."""
        init_db()
        mcp_server = create_mcp_server()
        mcp_starlette = mcp_server.streamable_http_app()
        raw_mcp_endpoint = next(
            route.app
            for route in mcp_starlette.routes
            if getattr(route, "path", None) == "/mcp"
        )
        mcp_holder.app = MCPAuthMiddleware(
            raw_mcp_endpoint,
            session_provider_getter=lambda: fastapi_app.dependency_overrides.get(get_db),
        )
        async with mcp_server.session_manager.run():
            try:
                yield
            finally:
                mcp_holder.app = None

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Backend commerce API for Twiggy Genie with code-level dietary/allergen "
            "guardrails, secure confirmation-based ordering, isolated eval user tokens, "
            "and an authenticated Streamable HTTP MCP server at /mcp."
        ),
        lifespan=lifespan,
    )

    # CORS configuration for future frontend development & MCP Inspector
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Mcp-Session-Id"],
    )

    # Consistent structured error responses
    @application.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        headers = {}
        if exc.status_code == 429 and isinstance(exc.details, dict):
            retry_after = exc.details.get("retry_after_seconds")
            if retry_after is not None:
                headers["Retry-After"] = str(retry_after)
        return JSONResponse(
            status_code=exc.status_code,
            headers=headers or None,
            content={
                "error": exc.message,
                "code": exc.code,
                "details": exc.details,
            },
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": "Request validation failed.",
                "code": "VALIDATION_ERROR",
                "details": {"errors": jsonable_encoder(exc.errors())},
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal server error. Check backend logs for details.",
                "code": "INTERNAL_SERVER_ERROR",
                "details": {"path": request.url.path},
            },
        )

    # Root summary endpoint
    @application.get("/", tags=["Health"])
    def root() -> dict:
        return {
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "docs_url": "/docs",
            "health_url": "/health",
            "mcp_url": "/mcp",
        }

    # Register REST API routers
    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(users.router)
    application.include_router(eval_routes.router)
    application.include_router(restaurants.router)
    application.include_router(dishes.router)
    application.include_router(cart.router)
    application.include_router(orders.router)
    application.include_router(owner.router)
    application.include_router(admin.router)
    application.include_router(chat.router)
    application.include_router(voice.router)

    # Mount authenticated Streamable HTTP MCP endpoint at exact path /mcp (no 307 redirect)
    application.router.routes.append(
        Route("/mcp", endpoint=mcp_holder, include_in_schema=False)
    )

    return application


app = create_app()
