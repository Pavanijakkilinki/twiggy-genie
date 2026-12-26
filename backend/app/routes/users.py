"""Authenticated user profile and address management routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.routes.deps import get_current_user
from app.schemas.user import AddressUpdateRequest, UserResponse, UserUpdateRequest
from app.services.auth_service import update_user_address, update_user_profile

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
def get_my_profile(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Retrieve the authenticated user's profile."""
    return UserResponse.model_validate(current_user)


@router.put("/me", response_model=UserResponse)
@router.patch("/me", response_model=UserResponse)
def update_my_profile(
    payload: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Update the authenticated user's profile settings."""
    user = update_user_profile(db, current_user, payload)
    return UserResponse.model_validate(user)


@router.put("/me/address", response_model=UserResponse)
def update_my_address(
    payload: AddressUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Update the authenticated user's delivery address and optional coordinates."""
    user = update_user_address(db, current_user, payload)
    return UserResponse.model_validate(user)
