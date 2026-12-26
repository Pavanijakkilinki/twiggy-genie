"""Restaurant Owner authentication and order confirmation API routes."""

from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.owner import RestaurantOwner
from app.routes.deps import get_current_owner, reject_customer_token_on_owner_auth
from app.schemas.common import MessageResponse
from app.schemas.order import AdvanceStatusRequest
from app.schemas.owner import (
    OwnerAuthResponse,
    OwnerCitySummary,
    OwnerDirectoryRestaurant,
    OwnerForgotPasswordRequest,
    OwnerForgotPasswordResponse,
    OwnerLoginRequest,
    OwnerOrderResponse,
    OwnerOrdersListResponse,
    OwnerProfileResponse,
    OwnerRegisterRequest,
    OwnerRegisterResponse,
    OwnerResendVerificationRequest,
    OwnerResetPasswordRequest,
    OwnerVerifyEmailRequest,
    OwnerVerifyEmailResponse,
    RejectOrderRequest,
)
from app.services.owner_service import (
    accept_order_by_owner,
    advance_order_by_owner,
    authenticate_owner,
    get_owner_order_detail,
    list_owner_cities,
    list_owner_orders,
    list_owner_restaurants_by_city,
    register_owner_account,
    reject_order_by_owner,
    request_owner_password_reset,
    resend_owner_verification,
    reset_owner_password,
    serialize_owner_profile,
    verify_owner_email,
)

router = APIRouter(prefix="/api/owner", tags=["Restaurant Owner"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/directory/cities", response_model=List[OwnerCitySummary])
def owner_directory_cities(
    db: Session = Depends(get_db),
) -> List[OwnerCitySummary]:
    """List all cities from the restaurant database for Step 1 of Owner Login."""
    return list_owner_cities(db)


@router.get("/directory/restaurants", response_model=List[OwnerDirectoryRestaurant])
def owner_directory_restaurants(
    city: str = Query(min_length=1, max_length=100),
    db: Session = Depends(get_db),
) -> List[OwnerDirectoryRestaurant]:
    """List minimal restaurant details (id, name, city) for the selected city."""
    return list_owner_restaurants_by_city(db, city)


@router.post("/auth/register", response_model=OwnerRegisterResponse, status_code=201)
def owner_register(
    payload: OwnerRegisterRequest,
    request: Request,
    _guard: None = Depends(reject_customer_token_on_owner_auth),
    db: Session = Depends(get_db),
) -> OwnerRegisterResponse:
    """Register a first-time restaurant owner (requires email verification & Admin approval)."""
    return register_owner_account(db, payload, client_ip=_client_ip(request))


@router.post("/auth/verify-email", response_model=OwnerVerifyEmailResponse)
def owner_verify_email(
    payload: OwnerVerifyEmailRequest,
    request: Request,
    _guard: None = Depends(reject_customer_token_on_owner_auth),
    db: Session = Depends(get_db),
) -> OwnerVerifyEmailResponse:
    """Verify an owner's email address using a 6-digit OTP or emailed verification link token."""
    return verify_owner_email(db, payload, client_ip=_client_ip(request))


@router.post("/auth/resend-verification", response_model=OwnerForgotPasswordResponse)
def owner_resend_verification(
    payload: OwnerResendVerificationRequest,
    request: Request,
    _guard: None = Depends(reject_customer_token_on_owner_auth),
    db: Session = Depends(get_db),
) -> OwnerForgotPasswordResponse:
    """Re-send an email verification OTP/link without enumerating accounts."""
    return resend_owner_verification(db, payload.email, client_ip=_client_ip(request))


@router.post("/auth/login", response_model=OwnerAuthResponse)
def owner_login(
    payload: OwnerLoginRequest,
    request: Request,
    _guard: None = Depends(reject_customer_token_on_owner_auth),
    db: Session = Depends(get_db),
) -> OwnerAuthResponse:
    """Authenticate a restaurant owner and issue a role-scoped JWT token."""
    owner, token = authenticate_owner(db, payload, client_ip=_client_ip(request))
    return OwnerAuthResponse(
        access_token=token,
        owner=serialize_owner_profile(owner),
    )


@router.post("/auth/forgot-password", response_model=OwnerForgotPasswordResponse)
def owner_forgot_password(
    payload: OwnerForgotPasswordRequest,
    request: Request,
    _guard: None = Depends(reject_customer_token_on_owner_auth),
    db: Session = Depends(get_db),
) -> OwnerForgotPasswordResponse:
    """Request a single-use, 15-minute password reset link for a restaurant owner."""
    return request_owner_password_reset(db, payload.email, client_ip=_client_ip(request))


@router.post("/auth/reset-password", response_model=MessageResponse)
def owner_reset_password(
    payload: OwnerResetPasswordRequest,
    request: Request,
    _guard: None = Depends(reject_customer_token_on_owner_auth),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Reset a restaurant owner's password using a valid, unused reset token."""
    reset_owner_password(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        client_ip=_client_ip(request),
    )
    return MessageResponse(
        message="Password reset successful. Please sign in with your new password."
    )


@router.get("/auth/me", response_model=OwnerProfileResponse)
def owner_me(
    current_owner: RestaurantOwner = Depends(get_current_owner),
) -> OwnerProfileResponse:
    """Return the authenticated restaurant owner's profile and restaurant info."""
    return serialize_owner_profile(current_owner)


@router.get("/orders", response_model=OwnerOrdersListResponse)
def owner_list_orders(
    bucket: Optional[str] = Query(
        default="all",
        description="Filter bucket: all | new | accepted | preparing | completed | rejected | cancelled",
    ),
    current_owner: RestaurantOwner = Depends(get_current_owner),
    db: Session = Depends(get_db),
) -> OwnerOrdersListResponse:
    """List orders strictly belonging to the authenticated owner's restaurant."""
    return list_owner_orders(db, current_owner, bucket=bucket)


@router.get("/orders/{order_id}", response_model=OwnerOrderResponse)
def owner_get_order(
    order_id: str,
    current_owner: RestaurantOwner = Depends(get_current_owner),
    db: Session = Depends(get_db),
) -> OwnerOrderResponse:
    """View details for a single order belonging to the owner's restaurant."""
    return get_owner_order_detail(db, current_owner, order_id)


@router.post("/orders/{order_id}/accept", response_model=OwnerOrderResponse)
def owner_accept_order(
    order_id: str,
    current_owner: RestaurantOwner = Depends(get_current_owner),
    db: Session = Depends(get_db),
) -> OwnerOrderResponse:
    """Accept a pending (PLACED) order belonging to the owner's restaurant."""
    return accept_order_by_owner(db, current_owner, order_id)


@router.post("/orders/{order_id}/reject", response_model=OwnerOrderResponse)
def owner_reject_order(
    order_id: str,
    payload: RejectOrderRequest,
    current_owner: RestaurantOwner = Depends(get_current_owner),
    db: Session = Depends(get_db),
) -> OwnerOrderResponse:
    """Reject a pending (PLACED) order with a mandatory rejection reason."""
    return reject_order_by_owner(db, current_owner, order_id, reason=payload.reason)


@router.post("/orders/{order_id}/advance-status", response_model=OwnerOrderResponse)
def owner_advance_order(
    order_id: str,
    payload: Optional[AdvanceStatusRequest] = Body(default=None),
    current_owner: RestaurantOwner = Depends(get_current_owner),
    db: Session = Depends(get_db),
) -> OwnerOrderResponse:
    """Advance an owned order strictly along PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
    target = payload.next_status if payload else None
    return advance_order_by_owner(db, current_owner, order_id, target_status=target)
