"""ASGI Bearer JWT authentication middleware for the /mcp endpoint.

Every request to /mcp must carry a valid `Authorization: Bearer <jwt>` header
issued by /api/auth/register, /api/auth/login, or /api/eval/token.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Optional

import jwt
from starlette.types import ASGIApp, Receive, Scope, Send

from app.mcp.helpers import (
    SessionProvider,
    _current_session_provider,
    current_mcp_user_id,
    mcp_db_session,
)
from app.services.auth_service import get_user_by_id
from app.utils.security import decode_access_token


async def _send_json_error(
    send: Send, status_code: int, message: str, code: str
) -> None:
    """Send a consistent JSON authentication error with WWW-Authenticate header."""
    body = json.dumps({"error": message, "code": code, "details": {}}).encode("utf-8")
    www_auth = f'Bearer error="invalid_token", error_description="{message}"'.encode(
        "utf-8"
    )
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"www-authenticate", www_auth),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _extract_bearer_token(scope: Scope) -> Optional[str]:
    """Extract Bearer token from the ASGI request headers (case-insensitive)."""
    for raw_name, raw_value in scope.get("headers", []):
        if raw_name.lower() == b"authorization":
            header_val = raw_value.decode("latin-1").strip()
            parts = header_val.split(None, 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                token = parts[1].strip()
                return token if token else None
            return ""  # Authorization header present but not Bearer
    return None


class MCPAuthMiddleware:
    """Strict JWT Bearer gate placed directly in front of the /mcp ASGI handler."""

    def __init__(
        self,
        app: ASGIApp,
        session_provider_getter: Optional[Callable[[], Optional[SessionProvider]]] = None,
    ) -> None:
        self.app = app
        self.session_provider_getter = session_provider_getter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Allow CORS preflight OPTIONS without auth
        if scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return

        token = _extract_bearer_token(scope)
        if token is None:
            await _send_json_error(
                send,
                status_code=401,
                message="Authentication required. Provide an Authorization: Bearer <token> header.",
                code="NOT_AUTHENTICATED",
            )
            return
        if token == "":
            await _send_json_error(
                send,
                status_code=401,
                message="Invalid authorization scheme. Expected Bearer token.",
                code="INVALID_AUTH_SCHEME",
            )
            return

        provider = (
            self.session_provider_getter() if self.session_provider_getter else None
        )
        provider_token = _current_session_provider.set(provider)
        user_token: Any = None
        try:
            try:
                payload = decode_access_token(token)
                role = str(payload.get("role") or "customer").lower()
                if role != "customer":
                    await _send_json_error(
                        send,
                        status_code=403,
                        message="Customer token required to access MCP ordering tools.",
                        code="CUSTOMER_ROLE_REQUIRED",
                    )
                    return
                sub = payload.get("sub")
                if sub is None:
                    raise ValueError("Missing subject claim.")
                user_id = int(sub)
            except (jwt.PyJWTError, ValueError, TypeError):
                await _send_json_error(
                    send,
                    status_code=401,
                    message="Invalid or expired authentication token.",
                    code="INVALID_TOKEN",
                )
                return

            with mcp_db_session() as db:
                user = get_user_by_id(db, user_id)
                if not user or not user.is_active:
                    await _send_json_error(
                        send,
                        status_code=401,
                        message="Authenticated user account not found or inactive.",
                        code="USER_NOT_FOUND",
                    )
                    return

            # Bind verified user_id strictly for the duration of this MCP request.
            user_token = current_mcp_user_id.set(user_id)
            scope["twiggy_user_id"] = user_id
            await self.app(scope, receive, send)
        finally:
            if user_token is not None:
                current_mcp_user_id.reset(user_token)
            _current_session_provider.reset(provider_token)
