"""Authentication, user profile, and evaluation token service."""

import secrets
import uuid
from typing import Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.cart import Cart
from app.models.user import User
from app.schemas.auth import EvalTokenRequest, LoginRequest, RegisterRequest
from app.schemas.user import AddressUpdateRequest, UserUpdateRequest
from app.utils.exceptions import AppError
from app.utils.security import create_access_token, hash_password, verify_password


def register_user(db: Session, payload: RegisterRequest) -> Tuple[User, str]:
    """Register a new standard user account and return (user, jwt_token)."""
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing:
        raise AppError(
            message="An account with this email already exists.",
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
        )

    user = User(
        name=payload.name.strip(),
        email=normalized_email,
        hashed_password=hash_password(payload.password),
        city=payload.city.strip(),
        delivery_address=payload.delivery_address.strip(),
        delivery_lat=payload.delivery_lat,
        delivery_lng=payload.delivery_lng,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.default_budget,
        is_eval_user=False,
        is_active=True,
    )
    db.add(user)
    db.flush()

    # Initialize an isolated empty cart for the new user
    db.add(Cart(user_id=user.id))
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email, is_eval_user=False)
    return user, token


def authenticate_user(db: Session, payload: LoginRequest) -> Tuple[User, str]:
    """Authenticate an existing user by email and password."""
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if not user or not verify_password(payload.password, user.hashed_password):
        raise AppError(
            message="Invalid email or password.",
            status_code=401,
            code="INVALID_CREDENTIALS",
        )
    if not user.is_active:
        raise AppError(
            message="User account is inactive.",
            status_code=403,
            code="ACCOUNT_INACTIVE",
        )

    token = create_access_token(
        user_id=user.id, email=user.email, is_eval_user=user.is_eval_user
    )
    return user, token


def create_eval_user_and_token(db: Session, payload: EvalTokenRequest) -> Tuple[User, str]:
    """Create a brand-new isolated evaluation user and return (user, jwt_token).

    Every call creates a fresh user with unique credentials so carts and orders
    are strictly isolated between evaluation runs.
    """
    unique_suffix = uuid.uuid4().hex[:12]
    eval_email = f"eval_{unique_suffix}@twiggy-genie.local"
    random_password = secrets.token_urlsafe(24)

    user = User(
        name=f"Eval User {unique_suffix[:6]}",
        email=eval_email,
        hashed_password=hash_password(random_password),
        city=payload.city.strip(),
        delivery_address=f"{payload.city.strip()} (Eval Default Address)",
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.budget,
        is_eval_user=True,
        is_active=True,
    )
    db.add(user)
    db.flush()

    db.add(Cart(user_id=user.id))
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email, is_eval_user=True)
    return user, token


def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    """Fetch a user by primary key."""
    return db.scalar(select(User).where(User.id == user_id))


def update_user_profile(db: Session, user: User, payload: UserUpdateRequest) -> User:
    """Update allowed fields on the authenticated user's profile."""
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if field in {"name", "city", "delivery_address"} and isinstance(value, str):
            value = value.strip()
        setattr(user, field, value)

    db.commit()
    db.refresh(user)
    return user


def update_user_address(db: Session, user: User, payload: AddressUpdateRequest) -> User:
    """Update the authenticated user's delivery address and optional coordinates."""
    user.delivery_address = payload.delivery_address.strip()
    if payload.city is not None:
        user.city = payload.city.strip()
    if payload.delivery_lat is not None:
        user.delivery_lat = payload.delivery_lat
    if payload.delivery_lng is not None:
        user.delivery_lng = payload.delivery_lng

    db.commit()
    db.refresh(user)
    return user
