"""Shared FastAPI dependencies for authentication."""

from typing import Optional

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.owner import RestaurantOwner
from app.models.user import User
from app.services.auth_service import get_user_by_id
from app.utils.exceptions import AppError
from app.utils.security import decode_access_token
from sqlalchemy import select
from sqlalchemy.orm import joinedload

bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_user_from_token(token: str, db: Session) -> User:
    """Decode JWT token and load the corresponding active customer User.

    Explicitly rejects restaurant-owner tokens so owner IDs can never collide with
    customer user IDs or access customer-only endpoints.
    """
    try:
        payload = decode_access_token(token)
        role = str(payload.get("role") or "customer").lower()
        if role != "customer":
            raise AppError(
                message="Customer authentication required. Restaurant owner tokens cannot access customer endpoints.",
                status_code=403,
                code="CUSTOMER_ROLE_REQUIRED",
            )
        sub = payload.get("sub")
        if sub is None:
            raise ValueError("Missing subject claim.")
        user_id = int(sub)
    except AppError:
        raise
    except (jwt.PyJWTError, ValueError, TypeError):
        raise AppError(
            message="Invalid or expired authentication token.",
            status_code=401,
            code="INVALID_TOKEN",
        )

    user = get_user_by_id(db, user_id)
    if not user or not user.is_active:
        raise AppError(
            message="Authenticated user account not found or inactive.",
            status_code=401,
            code="USER_NOT_FOUND",
        )
    return user


def get_current_owner(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> RestaurantOwner:
    """Require a valid Bearer JWT token issued for a restaurant owner."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise AppError(
            message="Restaurant owner authentication required. Provide a valid Bearer token.",
            status_code=401,
            code="NOT_AUTHENTICATED",
        )
    try:
        payload = decode_access_token(credentials.credentials)
        role = str(payload.get("role") or "customer").lower()
        if role != "owner":
            raise AppError(
                message="Restaurant owner access required. Customers cannot perform restaurant owner actions.",
                status_code=403,
                code="OWNER_ROLE_REQUIRED",
            )
        sub = payload.get("sub")
        if sub is None:
            raise ValueError("Missing subject claim.")
        owner_id = int(sub)
    except AppError:
        raise
    except (jwt.PyJWTError, ValueError, TypeError):
        raise AppError(
            message="Invalid or expired owner authentication token.",
            status_code=401,
            code="INVALID_TOKEN",
        )

    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner or not owner.is_active:
        raise AppError(
            message="Restaurant owner account not found or inactive.",
            status_code=401,
            code="OWNER_NOT_FOUND",
        )
    if not owner.email_verified or owner.approval_status != "APPROVED":
        raise AppError(
            message="Restaurant owner account is not yet verified and approved.",
            status_code=403,
            code="OWNER_NOT_APPROVED",
        )
    token_rest_id = payload.get("restaurant_id")
    if token_rest_id and token_rest_id != owner.restaurant_id:
        raise AppError(
            message="Owner token restaurant scope mismatch.",
            status_code=403,
            code="OWNER_SCOPE_MISMATCH",
        )
    token_ver = payload.get("ver")
    if token_ver is not None and int(token_ver) != int(owner.token_version or 1):
        raise AppError(
            message="Your session has expired after a password change. Please sign in again.",
            status_code=401,
            code="SESSION_INVALIDATED",
        )
    return owner


def get_current_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    """Require a valid Bearer JWT token issued with role='admin'."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise AppError(
            message="Admin authentication required. Provide a valid Bearer token.",
            status_code=401,
            code="NOT_AUTHENTICATED",
        )
    try:
        payload = decode_access_token(credentials.credentials)
        role = str(payload.get("role") or "").lower()
        if role != "admin":
            raise AppError(
                message="Admin authorization required.",
                status_code=403,
                code="ADMIN_ROLE_REQUIRED",
            )
        return payload
    except AppError:
        raise
    except (jwt.PyJWTError, ValueError, TypeError):
        raise AppError(
            message="Invalid or expired admin authentication token.",
            status_code=401,
            code="INVALID_TOKEN",
        )


def reject_customer_token_on_owner_auth(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> None:
    """Block authenticated customer JWTs from calling owner auth/reset endpoints."""
    if not credentials or credentials.scheme.lower() != "bearer":
        return
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        return
    role = str(payload.get("role") or "customer").lower()
    if role == "customer":
        raise AppError(
            message="Customers cannot access restaurant owner authentication or password reset endpoints.",
            status_code=403,
            code="OWNER_ROLE_REQUIRED",
        )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Require a valid Bearer JWT token and return the authenticated User."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise AppError(
            message="Authentication required. Provide a valid Bearer token.",
            status_code=401,
            code="NOT_AUTHENTICATED",
        )
    return _resolve_user_from_token(credentials.credentials, db)


def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Return the authenticated User if a Bearer token is provided, else None.

    If a token IS supplied but invalid/expired, rejects with 401 so callers never
    silently bypass user safety filters by sending a malformed token.
    """
    if not credentials:
        return None
    if credentials.scheme.lower() != "bearer":
        raise AppError(
            message="Invalid authorization scheme. Use Bearer token.",
            status_code=401,
            code="INVALID_AUTH_SCHEME",
        )
    return _resolve_user_from_token(credentials.credentials, db)
