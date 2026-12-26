"""Shared database session, user context, and error-formatting helpers for MCP tools.

All MCP tools reuse existing backend services with the exact same SQLAlchemy
session rules and JWT-authenticated user isolation as the REST API.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Generator, NoReturn, Optional

from mcp.server.fastmcp.exceptions import ToolError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.user import User
from app.services.auth_service import get_user_by_id
from app.utils.exceptions import AppError

# Per-request authenticated user ID populated by MCPAuthMiddleware after JWT validation.
current_mcp_user_id: ContextVar[Optional[int]] = ContextVar(
    "current_mcp_user_id", default=None
)

# Optional overrideable session factory (allows FastAPI dependency_overrides in tests
# without duplicating DB setup or importing app.main).
SessionProvider = Callable[[], Generator[Session, None, None]]
_current_session_provider: ContextVar[Optional[SessionProvider]] = ContextVar(
    "current_session_provider", default=None
)


@contextmanager
def mcp_db_session() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy Session using the active provider or default SessionLocal."""
    provider = _current_session_provider.get()
    if provider is not None:
        gen = provider()
        db = next(gen)
        try:
            yield db
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
    else:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()


def raise_mcp_error(
    message: str,
    code: str = "TOOL_ERROR",
    details: Optional[dict[str, Any]] = None,
) -> NoReturn:
    """Raise a structured JSON ToolError so MCP clients get isError=True + details."""
    payload = {
        "error": message,
        "code": code,
        "details": details or {},
    }
    raise ToolError(json.dumps(payload, ensure_ascii=False))


def raise_from_app_error(exc: AppError) -> NoReturn:
    """Translate a backend AppError into a structured MCP ToolError."""
    raise_mcp_error(message=exc.message, code=exc.code, details=exc.details)


def get_authenticated_mcp_user(db: Session) -> User:
    """Load the fresh User ORM record for the current authenticated MCP request."""
    user_id = current_mcp_user_id.get()
    if user_id is None:
        raise_mcp_error(
            message="Authentication required. Provide a valid Bearer JWT token.",
            code="NOT_AUTHENTICATED",
        )
    user = get_user_by_id(db, user_id)
    if not user or not user.is_active:
        raise_mcp_error(
            message="Authenticated user account not found or inactive.",
            code="USER_NOT_FOUND",
        )
    return user


def to_json_safe(data: Any) -> Any:
    """Convert Pydantic models / datetimes into plain JSON-serializable dicts."""
    if hasattr(data, "model_dump"):
        return data.model_dump(mode="json")
    return json.loads(json.dumps(data, default=str))
