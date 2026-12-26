"""Restaurant Owner authentication, authorization, and order confirmation service."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models.order import Order
from app.models.owner import (
    OwnerEmailAuditLog,
    OwnerEmailChangeRequest,
    OwnerEmailVerification,
    OwnerPasswordResetToken,
    RestaurantOwner,
)
from app.models.restaurant import Restaurant
from app.schemas.cart import PricingBreakdown
from app.schemas.order import OrderItemResponse
from app.schemas.owner import (
    AdminDashboardStatsResponse,
    AdminEmailAuditLogItem,
    AdminEmailChangeRequestItem,
    AdminEmailChangeResponse,
    AdminLoginRequest,
    AdminOwnerRegistrationItem,
    OwnerCitySummary,
    OwnerDirectoryRestaurant,
    OwnerForgotPasswordResponse,
    OwnerLoginRequest,
    OwnerOrderCounts,
    OwnerOrderCustomer,
    OwnerOrderResponse,
    OwnerOrdersListResponse,
    OwnerProfileResponse,
    OwnerRegisterRequest,
    OwnerRegisterResponse,
    OwnerVerifyEmailRequest,
    OwnerVerifyEmailResponse,
)
from app.services.email_service import (
    send_owner_email_change_otp_email,
    send_owner_password_reset_email,
    send_owner_status_email,
    send_owner_verification_email_with_status,
)
from app.services.order_service import (
    NEXT_STATUS_MAP,
    TERMINAL_STATUSES,
    derive_confirmation_status,
    derive_status_message,
)
from app.utils.exceptions import AppError
from app.utils.rate_limit import (
    admin_login_ip_limiter,
    owner_forgot_email_limiter,
    owner_forgot_ip_limiter,
    owner_login_ip_limiter,
    owner_register_ip_limiter,
    owner_reset_ip_limiter,
    owner_verify_ip_limiter,
)
from app.utils.sanitization import normalize_allergens
from app.utils.security import create_access_token, ensure_utc, hash_password, utc_now, verify_password

# Demo restaurant owner accounts for testing (idempotent seeding only; never overwrites data).
DEMO_OWNERS: List[Dict[str, str]] = [
    {
        "restaurant_id": "R001",
        "name": "Chaat Hub 1 Owner",
        "email": "owner.r001@twiggygenie.demo",
        "password": "Owner@123",
    },
    {
        "restaurant_id": "R002",
        "name": "Dosa Express 2 Owner",
        "email": "owner.r002@twiggygenie.demo",
        "password": "Owner@123",
    },
    {
        "restaurant_id": "R004",
        "name": "Royal Corner 4 Owner",
        "email": "owner.r004@twiggygenie.demo",
        "password": "Owner@123",
    },
]

_BUCKET_STATUSES: Dict[str, set[str]] = {
    "new": {"PLACED"},
    "accepted": {"ACCEPTED"},
    "preparing": {"PREPARING", "OUT_FOR_DELIVERY"},
    "completed": {"DELIVERED"},
    "rejected": {"REJECTED"},
    "cancelled": {"CANCELLED"},
}


def serialize_owner_profile(owner: RestaurantOwner) -> OwnerProfileResponse:
    """Convert a RestaurantOwner ORM row to a safe public profile schema."""
    rest = owner.restaurant
    return OwnerProfileResponse(
        id=owner.id,
        name=owner.name,
        email=owner.email,
        role="owner",
        restaurant_id=owner.restaurant_id,
        restaurant_name=rest.name if rest else owner.restaurant_id,
        restaurant_city=rest.city if rest else "",
        restaurant_cuisine=rest.cuisine if rest else "",
        restaurant_is_open=bool(rest.is_open) if rest else False,
        is_active=owner.is_active,
        email_verified=bool(owner.email_verified),
        verified_email=owner.verified_email,
        email_locked_at=ensure_utc(owner.email_locked_at) if owner.email_locked_at else None,
        approval_status=owner.approval_status or "APPROVED",
        is_demo_account=bool(owner.is_demo_account),
        created_at=ensure_utc(owner.created_at),
    )


def serialize_owner_order(order: Order) -> OwnerOrderResponse:
    """Convert an Order ORM row with customer & item details for the Owner Dashboard."""
    settings = get_settings()
    customer = order.user
    items = [
        OrderItemResponse(
            dish_id=item.dish_id,
            dish_name=item.dish_name,
            veg_type=item.veg_type,
            jain_friendly=item.jain_friendly,
            allergens=normalize_allergens(item.allergens),
            unit_price=round(float(item.unit_price), 2),
            quantity=item.quantity,
            line_total=round(float(item.line_total), 2),
            prep_minutes=item.prep_minutes,
        )
        for item in order.items
    ]
    pricing = PricingBreakdown(
        subtotal=round(float(order.subtotal), 2),
        delivery_fee=round(float(order.delivery_fee), 2),
        platform_fee=round(float(order.platform_fee), 2),
        taxes=round(float(order.taxes), 2),
        total_amount=round(float(order.total_amount), 2),
        requires_high_value_confirmation=float(order.total_amount)
        > settings.HIGH_VALUE_ORDER_THRESHOLD,
        high_value_threshold=settings.HIGH_VALUE_ORDER_THRESHOLD,
    )
    return OwnerOrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        status=order.status,
        confirmation_status=derive_confirmation_status(order.status),
        status_message=derive_status_message(order.status, order.rejection_reason),
        customer=OwnerOrderCustomer(
            id=customer.id if customer else order.user_id,
            name=customer.name if customer else "Customer",
            email=customer.email if customer else "",
            city=customer.city if customer else order.delivery_city,
        ),
        items=items,
        pricing=pricing,
        delivery_address=order.delivery_address,
        delivery_city=order.delivery_city,
        distance_km=order.distance_km,
        estimated_prep_minutes=order.estimated_prep_minutes,
        estimated_travel_minutes=order.estimated_travel_minutes,
        estimated_eta_minutes=order.estimated_eta_minutes,
        high_value_confirmed=order.high_value_confirmed,
        cancellation_reason=order.cancellation_reason,
        rejection_reason=order.rejection_reason,
        owner_decision_at=ensure_utc(order.owner_decision_at)
        if order.owner_decision_at
        else None,
        created_at=ensure_utc(order.created_at),
        updated_at=ensure_utc(order.updated_at),
    )


def _hash_reset_token(raw_token: str) -> str:
    """Hash a raw password-reset token with SHA-256 before storing or querying."""
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def _invalidate_open_reset_tokens(db: Session, owner_id: int) -> None:
    """Invalidate all previously issued unused reset tokens for an owner."""
    open_tokens = db.scalars(
        select(OwnerPasswordResetToken).where(
            OwnerPasswordResetToken.owner_id == owner_id,
            OwnerPasswordResetToken.used_at.is_(None),
            OwnerPasswordResetToken.is_invalidated.is_(False),
        )
    ).all()
    for row in open_tokens:
        row.is_invalidated = True


def list_owner_cities(db: Session) -> List[OwnerCitySummary]:
    """Return all cities present in the restaurants database with real counts."""
    rows = db.execute(
        select(Restaurant.city, func.count(Restaurant.id))
        .group_by(Restaurant.city)
        .order_by(Restaurant.city.asc())
    ).all()
    preferred_order = ["Hyderabad", "Bengaluru", "Mumbai", "Delhi", "Chennai", "Pune"]
    order_rank = {name.lower(): idx for idx, name in enumerate(preferred_order)}
    summaries = [
        OwnerCitySummary(city=city, restaurant_count=int(count))
        for city, count in rows
        if city and str(city).strip()
    ]
    summaries.sort(key=lambda s: (order_rank.get(s.city.strip().lower(), 999), s.city.lower()))
    return summaries


MAX_OTP_ATTEMPTS = 5


def _invalidate_open_email_verifications(db: Session, owner_id: int) -> None:
    """Invalidate all prior unused email verification OTPs/links for an owner."""
    rows = db.scalars(
        select(OwnerEmailVerification).where(
            OwnerEmailVerification.owner_id == owner_id,
            OwnerEmailVerification.used_at.is_(None),
            OwnerEmailVerification.is_invalidated.is_(False),
        )
    ).all()
    for row in rows:
        row.is_invalidated = True


def issue_owner_email_verification(
    db: Session,
    owner: RestaurantOwner,
) -> Tuple[str, str]:
    """Generate a single-use 6-digit OTP + secure link token (stored hashed only).

    Returns (otp_code, verify_url). Callers MUST NEVER log or expose these in HTTP responses.
    """
    settings = get_settings()
    _invalidate_open_email_verifications(db, owner.id)

    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    link_token = secrets.token_urlsafe(32)
    now = utc_now()
    expires_at = now + timedelta(minutes=settings.OWNER_OTP_TTL_MINUTES)

    db.add(
        OwnerEmailVerification(
            owner_id=owner.id,
            otp_hash=_hash_reset_token(f"{owner.id}:{otp_code}"),
            link_token_hash=_hash_reset_token(link_token),
            attempts=0,
            expires_at=expires_at,
            used_at=None,
            is_invalidated=False,
            created_at=now,
        )
    )
    db.commit()

    verify_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/owner/verify-email?token={link_token}"
    return otp_code, verify_url


def list_owner_restaurants_by_city(db: Session, city: str) -> List[OwnerDirectoryRestaurant]:
    """Return minimal restaurant details + non-sensitive ownership status flags for a city."""
    cleaned_city = (city or "").strip()
    if not cleaned_city:
        raise AppError(
            message="Please select a valid city.",
            status_code=400,
            code="CITY_REQUIRED",
        )
    rows = db.scalars(
        select(Restaurant)
        .where(func.lower(Restaurant.city) == cleaned_city.lower())
        .order_by(Restaurant.id.asc())
    ).all()
    if not rows:
        return []

    rest_ids = [r.id for r in rows]
    owners = db.scalars(
        select(RestaurantOwner).where(RestaurantOwner.restaurant_id.in_(rest_ids))
    ).all()
    owners_by_rest: Dict[str, List[RestaurantOwner]] = {}
    for o in owners:
        owners_by_rest.setdefault(o.restaurant_id, []).append(o)

    result: List[OwnerDirectoryRestaurant] = []
    for r in rows:
        r_owners = owners_by_rest.get(r.id, [])
        has_real_approved = any(
            o.approval_status == "APPROVED" and o.is_active and not o.is_demo_account
            for o in r_owners
        )
        has_pending = any(
            o.approval_status in {"PENDING_EMAIL_VERIFICATION", "PENDING_ADMIN_APPROVAL"}
            and not o.is_demo_account
            for o in r_owners
        )
        has_demo_only = (not has_real_approved) and any(
            o.is_demo_account and o.is_active for o in r_owners
        )
        result.append(
            OwnerDirectoryRestaurant(
                id=r.id,
                name=r.name,
                city=r.city,
                has_active_owner=has_real_approved,
                has_pending_claim=has_pending,
                is_demo_only=has_demo_only,
            )
        )
    return result


def register_owner_account(
    db: Session,
    payload: OwnerRegisterRequest,
    client_ip: str = "unknown",
) -> OwnerRegisterResponse:
    """Submit a first-time restaurant owner registration with email verification & Admin approval.

    Security:
    - Never uses shared/default passwords — stores bcrypt hash of owner's personal password.
    - Enforces unique email across all owners.
    - Enforces ONE authorized primary owner per restaurant (blocks claims on already-claimed
      verified restaurants or restaurants with an active pending claim).
    - Starts inactive (`is_active=False`, `email_verified=False`,
      `approval_status='PENDING_EMAIL_VERIFICATION'`). Cannot log in until email is verified
      AND Admin approves!
    """
    owner_register_ip_limiter.check_and_record(
        f"reg-ip:{client_ip}",
        message="Too many registration attempts. Please wait a few minutes and try again.",
    )

    rest_id = payload.restaurant_id.strip().upper()
    restaurant = db.scalar(select(Restaurant).where(Restaurant.id == rest_id))
    if not restaurant:
        raise AppError(
            message=f"Restaurant '{rest_id}' was not found.",
            status_code=404,
            code="RESTAURANT_NOT_FOUND",
        )

    normalized_email = payload.email.strip().lower()
    existing_email = db.scalar(
        select(RestaurantOwner).where(func.lower(RestaurantOwner.email) == normalized_email)
    )
    if existing_email:
        raise AppError(
            message="An owner account with this email address already exists.",
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
        )

    existing_rest_owners = db.scalars(
        select(RestaurantOwner).where(RestaurantOwner.restaurant_id == restaurant.id)
    ).all()
    if any(
        o.approval_status == "APPROVED" and o.is_active and not o.is_demo_account
        for o in existing_rest_owners
    ):
        raise AppError(
            message=(
                "This restaurant already has an authorized primary owner account. "
                "Please use Existing Owner Login or contact Admin support."
            ),
            status_code=409,
            code="RESTAURANT_ALREADY_CLAIMED",
        )
    if any(
        o.approval_status in {"PENDING_EMAIL_VERIFICATION", "PENDING_ADMIN_APPROVAL"}
        and not o.is_demo_account
        for o in existing_rest_owners
    ):
        raise AppError(
            message=(
                "A registration request for this restaurant is already pending verification "
                "or Admin approval."
            ),
            status_code=409,
            code="REGISTRATION_PENDING",
        )

    now = utc_now()
    owner = RestaurantOwner(
        name=payload.full_name.strip(),
        email=normalized_email,
        hashed_password=hash_password(payload.password),
        restaurant_id=restaurant.id,
        is_active=False,
        email_verified=False,
        approval_status="PENDING_EMAIL_VERIFICATION",
        is_primary_owner=False,
        is_demo_account=False,
        token_version=1,
        created_at=now,
        updated_at=now,
    )
    db.add(owner)
    db.commit()
    db.refresh(owner)

    settings = get_settings()
    otp_code, verify_url = issue_owner_email_verification(db, owner)
    email_sent = False
    smtp_err: Optional[str] = None
    if settings.is_email_configured:
        email_sent, smtp_err = send_owner_verification_email_with_status(
            to_email=owner.email,
            owner_name=owner.name,
            restaurant_label=f"{restaurant.name} ({restaurant.id})",
            otp_code=otp_code,
            verify_url=verify_url,
        )

    if email_sent:
        return OwnerRegisterResponse(
            message=(
                f"A 6-digit verification OTP has been sent to {owner.email} "
                f"(valid for {settings.OWNER_OTP_TTL_MINUTES} minutes). "
                "Please check your inbox (and spam folder), then verify below."
            ),
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            email=owner.email,
            approval_status=owner.approval_status,
            email_verified=False,
            email_configured=True,
            delivery_notice=None,
        )

    if settings.is_email_configured and not email_sent:
        return OwnerRegisterResponse(
            message=(
                "Registration saved, but we could not deliver the verification OTP email right now. "
                "Please use 'Resend verification code' to retry."
            ),
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            email=owner.email,
            approval_status=owner.approval_status,
            email_verified=False,
            email_configured=False,
            delivery_notice=smtp_err or "SMTP delivery failed. Please retry shortly.",
        )

    notice = (
        "Email delivery is not configured on this server (set SMTP_HOST, SMTP_USERNAME, "
        "SMTP_PASSWORD, and SMTP_FROM_EMAIL in backend/.env). No email was sent."
    )
    if settings.APP_ENV.lower() != "production":
        notice += (
            " For local development testing, run: "
            f"python backend/scripts/dev_issue_owner_verification.py {owner.email}"
        )
    return OwnerRegisterResponse(
        message=(
            "Registration saved! Verify your email to submit your request for Admin approval."
        ),
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        email=owner.email,
        approval_status=owner.approval_status,
        email_verified=False,
        email_configured=False,
        delivery_notice=notice,
    )


def verify_owner_email(
    db: Session,
    payload: OwnerVerifyEmailRequest,
    client_ip: str = "unknown",
) -> OwnerVerifyEmailResponse:
    """Verify an owner's email via single-use OTP or link token and move to PENDING_ADMIN_APPROVAL."""
    owner_verify_ip_limiter.check_and_record(
        f"verify-ip:{client_ip}",
        message="Too many verification attempts. Please wait a few minutes and try again.",
    )

    now = utc_now()
    row: Optional[OwnerEmailVerification] = None
    owner: Optional[RestaurantOwner] = None

    if payload.token and payload.token.strip():
        tok_hash = _hash_reset_token(payload.token)
        row = db.scalar(
            select(OwnerEmailVerification)
            .options(joinedload(OwnerEmailVerification.owner).joinedload(RestaurantOwner.restaurant))
            .where(OwnerEmailVerification.link_token_hash == tok_hash)
        )
        if not row:
            raise AppError(
                message="Invalid email verification link.",
                status_code=400,
                code="INVALID_VERIFICATION_TOKEN",
            )
        owner = row.owner
    else:
        normalized_email = (payload.email or "").strip().lower()
        owner = db.scalar(
            select(RestaurantOwner)
            .options(joinedload(RestaurantOwner.restaurant))
            .where(func.lower(RestaurantOwner.email) == normalized_email)
        )
        if not owner:
            raise AppError(
                message="Invalid email or verification code.",
                status_code=400,
                code="INVALID_VERIFICATION_OTP",
            )
        if owner.email_verified:
            return OwnerVerifyEmailResponse(
                message="Email is already verified. Your registration status is below.",
                email_verified=True,
                approval_status=owner.approval_status,
                restaurant_id=owner.restaurant_id,
                restaurant_name=owner.restaurant.name if owner.restaurant else owner.restaurant_id,
            )
        row = db.scalar(
            select(OwnerEmailVerification)
            .where(
                OwnerEmailVerification.owner_id == owner.id,
                OwnerEmailVerification.used_at.is_(None),
                OwnerEmailVerification.is_invalidated.is_(False),
            )
            .order_by(OwnerEmailVerification.created_at.desc(), OwnerEmailVerification.id.desc())
            .limit(1)
        )
        if not row:
            raise AppError(
                message="No active verification code found. Please request a new code.",
                status_code=400,
                code="INVALID_VERIFICATION_OTP",
            )

    if row.used_at is not None:
        raise AppError(
            message="This verification code or link has already been used.",
            status_code=400,
            code="VERIFICATION_ALREADY_USED",
        )
    if row.is_invalidated:
        raise AppError(
            message="This verification code or link is no longer valid. Please request a new one.",
            status_code=400,
            code="VERIFICATION_INVALIDATED",
        )
    if ensure_utc(row.expires_at) <= now:
        row.is_invalidated = True
        db.commit()
        raise AppError(
            message="This verification code or link has expired. Please request a new one.",
            status_code=400,
            code="VERIFICATION_EXPIRED",
        )

    # Check OTP when verifying with code
    if not (payload.token and payload.token.strip()):
        expected_hash = _hash_reset_token(f"{owner.id}:{(payload.otp or '').strip()}")
        if not secrets.compare_digest(row.otp_hash, expected_hash):
            row.attempts = int(row.attempts or 0) + 1
            if row.attempts >= MAX_OTP_ATTEMPTS:
                row.is_invalidated = True
            db.commit()
            raise AppError(
                message="Invalid email or verification code.",
                status_code=400,
                code="INVALID_VERIFICATION_OTP",
            )

    # Mark email verified and permanently lock the canonical login email identity.
    row.used_at = now
    row.is_invalidated = True
    _invalidate_open_email_verifications(db, owner.id)
    canonical_email = owner.email.strip().lower()
    owner.email = canonical_email
    owner.email_verified = True
    if not owner.verified_email:
        owner.verified_email = canonical_email
        owner.email_locked_at = now
    if owner.approval_status == "PENDING_EMAIL_VERIFICATION":
        owner.approval_status = "PENDING_ADMIN_APPROVAL"
    owner.updated_at = now
    db.commit()

    return OwnerVerifyEmailResponse(
        message=(
            "Email verified! Your registration has been submitted for Admin approval. "
            "You will be able to sign in once Admin activates your account."
        ),
        email_verified=True,
        approval_status=owner.approval_status,
        restaurant_id=owner.restaurant_id,
        restaurant_name=owner.restaurant.name if owner.restaurant else owner.restaurant_id,
    )


def resend_owner_verification(
    db: Session,
    email: str,
    client_ip: str = "unknown",
) -> OwnerForgotPasswordResponse:
    """Re-issue an email verification OTP/link without leaking whether an email exists."""
    normalized_email = email.strip().lower()
    owner_forgot_ip_limiter.check_and_record(
        f"resend-ip:{client_ip}",
        message="Too many verification resend requests. Please wait before trying again.",
    )
    owner_forgot_email_limiter.check_and_record(
        f"resend-email:{normalized_email}",
        message="Too many verification resend requests for this email. Please wait before trying again.",
    )

    settings = get_settings()
    email_configured = settings.is_email_configured
    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(
            func.lower(RestaurantOwner.email) == normalized_email,
            RestaurantOwner.email_verified.is_(False),
            RestaurantOwner.approval_status == "PENDING_EMAIL_VERIFICATION",
        )
    )
    email_sent = False
    smtp_err: Optional[str] = None
    if owner:
        otp_code, verify_url = issue_owner_email_verification(db, owner)
        if email_configured:
            rlabel = (
                f"{owner.restaurant.name} ({owner.restaurant_id})"
                if owner.restaurant
                else owner.restaurant_id
            )
            email_sent, smtp_err = send_owner_verification_email_with_status(
                owner.email, owner.name, rlabel, otp_code, verify_url
            )

    if email_configured:
        if owner and not email_sent:
            raise AppError(
                message=smtp_err or "Could not deliver the verification OTP email right now. Please try again.",
                status_code=502,
                code="EMAIL_DELIVERY_FAILED",
            )
        return OwnerForgotPasswordResponse(
            message=(
                f"If an unverified registration matches that email, a new 6-digit verification OTP "
                f"has been sent (valid for {settings.OWNER_OTP_TTL_MINUTES} minutes)."
            ),
            email_configured=True,
            delivery_notice=None,
        )
    notice = (
        "Email delivery is not configured on this server (set SMTP_HOST, SMTP_USERNAME, "
        "SMTP_PASSWORD, and SMTP_FROM_EMAIL in backend/.env). No email was sent."
    )
    if settings.APP_ENV.lower() != "production":
        notice += (
            " For local development testing, run: "
            "python backend/scripts/dev_issue_owner_verification.py <owner_email>"
        )
    return OwnerForgotPasswordResponse(
        message="If an unverified registration matches that email, a new code was prepared — email delivery is not configured.",
        email_configured=False,
        delivery_notice=notice,
    )


def authenticate_owner(
    db: Session,
    payload: OwnerLoginRequest,
    client_ip: str = "unknown",
) -> Tuple[RestaurantOwner, str]:
    """Authenticate a restaurant owner (case-insensitive email) and issue a role-scoped JWT.

    Security:
    - When `payload.restaurant_id` is supplied (City -> Restaurant -> Login UI), verifies
      that the authenticated owner's DB `restaurant_id` matches the selected restaurant.
      Mismatch, unknown email, or wrong password all return the exact same non-enumerating
      error: "This account is not authorized for the selected restaurant."
    - The issued JWT ALWAYS carries `owner.restaurant_id` from the database, never trusting
      the client-provided `restaurant_id`.
    """
    rate_key = f"login:{client_ip}"
    owner_login_ip_limiter.assert_not_limited(
        rate_key,
        message="Too many failed login attempts. Please wait a few minutes and try again.",
    )

    normalized_email = payload.email.strip().lower()
    selected_restaurant_id = (payload.restaurant_id or "").strip().upper() or None

    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(
            func.lower(
                func.coalesce(RestaurantOwner.verified_email, RestaurantOwner.email)
            )
            == normalized_email
        )
    )
    credentials_valid = bool(owner and verify_password(payload.password, owner.hashed_password))
    # Extra explicit canonical identity check when verified_email is locked.
    if owner and owner.verified_email and owner.verified_email.strip().lower() != normalized_email:
        credentials_valid = False

    if selected_restaurant_id is not None:
        if (
            not credentials_valid
            or not owner
            or owner.restaurant_id.strip().upper() != selected_restaurant_id
        ):
            owner_login_ip_limiter.record_failure(rate_key)
            raise AppError(
                message="This account is not authorized for the selected restaurant.",
                status_code=403,
                code="OWNER_RESTAURANT_MISMATCH",
            )
    elif not credentials_valid or not owner:
        owner_login_ip_limiter.record_failure(rate_key)
        raise AppError(
            message="Invalid restaurant owner email or password.",
            status_code=401,
            code="INVALID_CREDENTIALS",
        )

    settings = get_settings()
    if owner.approval_status == "REJECTED":
        note = (owner.admin_notes or "").strip()
        raise AppError(
            message=(
                f"Your registration was rejected by Admin: {note}"
                if note
                else "Your registration was rejected by Admin."
            ),
            status_code=403,
            code="REGISTRATION_REJECTED",
        )
    if not owner.email_verified:
        raise AppError(
            message="Please verify your email address before signing in.",
            status_code=403,
            code="EMAIL_NOT_VERIFIED",
        )
    if owner.approval_status == "PENDING_ADMIN_APPROVAL":
        raise AppError(
            message=(
                "Your email is verified and your registration is pending Admin approval. "
                "You can sign in once Admin activates your account."
            ),
            status_code=403,
            code="PENDING_ADMIN_APPROVAL",
        )
    if owner.is_demo_account and not settings.ALLOW_DEMO_OWNER_LOGIN:
        raise AppError(
            message=(
                "Shared demo owner logins are disabled in this environment. "
                "Please register with your own email or ask Admin for a password-setup invite."
            ),
            status_code=403,
            code="DEMO_LOGIN_DISABLED",
        )
    if not owner.is_active:
        raise AppError(
            message="Restaurant owner account is inactive.",
            status_code=403,
            code="ACCOUNT_INACTIVE",
        )

    owner_login_ip_limiter.reset_key(rate_key)
    token = create_access_token(
        user_id=owner.id,
        email=owner.email,
        is_eval_user=False,
        role="owner",
        restaurant_id=owner.restaurant_id,
        token_version=int(owner.token_version or 1),
    )
    return owner, token


def issue_owner_reset_token(
    db: Session,
    owner: RestaurantOwner,
    requested_ip: Optional[str] = None,
) -> Tuple[str, str]:
    """Invalidate previous tokens, create a fresh single-use 15-min token (stored hashed only).

    Returns (raw_token, reset_url). Callers MUST NEVER expose raw_token in API responses or logs.
    """
    settings = get_settings()
    _invalidate_open_reset_tokens(db, owner.id)

    raw_token = secrets.token_urlsafe(32)
    now = utc_now()
    expires_at = now + timedelta(minutes=settings.OWNER_RESET_TOKEN_TTL_MINUTES)

    db.add(
        OwnerPasswordResetToken(
            owner_id=owner.id,
            token_hash=_hash_reset_token(raw_token),
            expires_at=expires_at,
            used_at=None,
            is_invalidated=False,
            requested_ip=(requested_ip or "")[:64] or None,
            created_at=now,
        )
    )
    db.commit()

    base = settings.FRONTEND_BASE_URL.rstrip("/")
    reset_url = f"{base}/owner/reset-password?token={raw_token}"
    return raw_token, reset_url


def request_owner_password_reset(
    db: Session,
    email: str,
    client_ip: str = "unknown",
) -> OwnerForgotPasswordResponse:
    """Process a forgot-password request without revealing whether the email exists."""
    normalized_email = email.strip().lower()
    owner_forgot_ip_limiter.check_and_record(
        f"forgot-ip:{client_ip}",
        message="Too many password reset requests from this network. Please wait before trying again.",
    )
    owner_forgot_email_limiter.check_and_record(
        f"forgot-email:{normalized_email}",
        message="Too many password reset requests for this email. Please wait before trying again.",
    )

    settings = get_settings()
    email_configured = settings.is_email_configured

    owner = db.scalar(
        select(RestaurantOwner).where(
            func.lower(
                func.coalesce(RestaurantOwner.verified_email, RestaurantOwner.email)
            )
            == normalized_email,
            RestaurantOwner.email_verified.is_(True),
            RestaurantOwner.is_active.is_(True),
            RestaurantOwner.approval_status == "APPROVED",
        )
    )
    if owner:
        target_email = (owner.verified_email or owner.email).strip().lower()
        _raw_token, reset_url = issue_owner_reset_token(db, owner, requested_ip=client_ip)
        if email_configured:
            send_owner_password_reset_email(target_email, owner.name, reset_url)

    # Identical generic message whether or not the email is registered (prevents enumeration)
    if email_configured:
        return OwnerForgotPasswordResponse(
            message=(
                "If a registered restaurant owner account matches that email, "
                "a password reset link has been sent (valid for 15 minutes)."
            ),
            email_configured=True,
            delivery_notice=None,
        )

    dev_notice = (
        "Email delivery is not configured on this server (missing SMTP_HOST / SMTP_FROM_EMAIL "
        "in backend/.env). No email was sent."
    )
    if settings.APP_ENV.lower() != "production":
        dev_notice += (
            " For local development testing, run: "
            "python backend/scripts/dev_issue_owner_reset.py <owner_email>"
        )

    return OwnerForgotPasswordResponse(
        message=(
            "If a registered restaurant owner account matches that email, "
            "a reset token was prepared — however, email delivery is not configured."
        ),
        email_configured=False,
        delivery_notice=dev_notice,
    )


def reset_owner_password(
    db: Session,
    raw_token: str,
    new_password: str,
    client_ip: str = "unknown",
) -> None:
    """Validate a single-use reset token, update the owner password hash, and revoke sessions."""
    owner_reset_ip_limiter.check_and_record(
        f"reset-ip:{client_ip}",
        message="Too many password reset attempts. Please wait a few minutes and try again.",
    )

    token_hash = _hash_reset_token(raw_token)
    row = db.scalar(
        select(OwnerPasswordResetToken)
        .options(joinedload(OwnerPasswordResetToken.owner))
        .where(OwnerPasswordResetToken.token_hash == token_hash)
    )
    if not row:
        raise AppError(
            message="Invalid or unrecognized password reset link.",
            status_code=400,
            code="INVALID_RESET_TOKEN",
        )
    if row.used_at is not None:
        raise AppError(
            message="This password reset link has already been used. Please request a new one.",
            status_code=400,
            code="RESET_TOKEN_ALREADY_USED",
        )
    if row.is_invalidated:
        raise AppError(
            message="This password reset link is no longer valid. Please request a new one.",
            status_code=400,
            code="RESET_TOKEN_INVALIDATED",
        )

    now = utc_now()
    if ensure_utc(row.expires_at) <= now:
        row.is_invalidated = True
        db.commit()
        raise AppError(
            message="This password reset link has expired (15-minute limit). Please request a new one.",
            status_code=400,
            code="RESET_TOKEN_EXPIRED",
        )

    owner = row.owner
    if not owner or not owner.is_active:
        raise AppError(
            message="Associated restaurant owner account is unavailable.",
            status_code=400,
            code="INVALID_RESET_TOKEN",
        )

    # Update password hash, invalidate all previous sessions via token_version bump, consume token
    owner.hashed_password = hash_password(new_password)
    owner.token_version = int(owner.token_version or 1) + 1
    owner.updated_at = now
    row.used_at = now
    row.is_invalidated = True
    _invalidate_open_reset_tokens(db, owner.id)
    db.commit()


def _get_owned_order_or_forbid(db: Session, owner: RestaurantOwner, order_id: str) -> Order:
    """Fetch an order and strictly verify it belongs to the owner's restaurant."""
    order = db.scalar(
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.user))
        .where(Order.id == order_id.strip())
        .execution_options(populate_existing=True)
    )
    if not order:
        raise AppError(
            message=f"Order '{order_id}' not found.",
            status_code=404,
            code="ORDER_NOT_FOUND",
        )
    if order.restaurant_id != owner.restaurant_id:
        raise AppError(
            message="Access denied. You can only view or manage orders for your own restaurant.",
            status_code=403,
            code="FORBIDDEN_OTHER_RESTAURANT",
        )
    return order


def list_owner_orders(
    db: Session,
    owner: RestaurantOwner,
    bucket: Optional[str] = None,
) -> OwnerOrdersListResponse:
    """Return orders belonging strictly to the authenticated owner's restaurant + counts."""
    all_orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.user))
        .where(func.upper(Order.restaurant_id) == owner.restaurant_id.strip().upper())
        .order_by(Order.created_at.desc(), Order.id.desc())
        .execution_options(populate_existing=True)
    ).unique().all()

    counts = OwnerOrderCounts(total=len(all_orders))
    for order in all_orders:
        if order.status == "PLACED":
            counts.new += 1
        elif order.status == "ACCEPTED":
            counts.accepted += 1
        elif order.status in {"PREPARING", "OUT_FOR_DELIVERY"}:
            counts.preparing += 1
        elif order.status == "DELIVERED":
            counts.completed += 1
        elif order.status == "REJECTED":
            counts.rejected += 1
        elif order.status == "CANCELLED":
            counts.cancelled += 1

    norm_bucket = (bucket or "all").strip().lower()
    if norm_bucket != "all" and norm_bucket in _BUCKET_STATUSES:
        allowed = _BUCKET_STATUSES[norm_bucket]
        filtered = [o for o in all_orders if o.status in allowed]
    else:
        filtered = list(all_orders)

    return OwnerOrdersListResponse(
        restaurant_id=owner.restaurant_id,
        restaurant_name=owner.restaurant.name if owner.restaurant else owner.restaurant_id,
        counts=counts,
        orders=[serialize_owner_order(o) for o in filtered],
    )


def get_owner_order_detail(
    db: Session, owner: RestaurantOwner, order_id: str
) -> OwnerOrderResponse:
    """Return a single order scoped strictly to the owner's restaurant."""
    order = _get_owned_order_or_forbid(db, owner, order_id)
    return serialize_owner_order(order)


def accept_order_by_owner(
    db: Session, owner: RestaurantOwner, order_id: str
) -> OwnerOrderResponse:
    """Accept a pending (PLACED) order belonging to the owner's restaurant."""
    order = _get_owned_order_or_forbid(db, owner, order_id)
    if order.status in {"ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"}:
        raise AppError(
            message=f"Order '{order.id}' has already been accepted (current status: {order.status}).",
            status_code=409,
            code="ORDER_ALREADY_DECIDED",
        )
    if order.status == "REJECTED":
        raise AppError(
            message=f"Order '{order.id}' has already been rejected and cannot be accepted.",
            status_code=409,
            code="ORDER_ALREADY_DECIDED",
        )
    if order.status == "CANCELLED":
        raise AppError(
            message=f"Order '{order.id}' was cancelled by the customer and cannot be accepted.",
            status_code=400,
            code="ORDER_CANCELLED",
        )
    if order.status != "PLACED":
        raise AppError(
            message=f"Cannot accept order in '{order.status}' status.",
            status_code=400,
            code="INVALID_STATUS_TRANSITION",
        )

    now = utc_now()
    order.status = "ACCEPTED"
    order.owner_decision_at = now
    order.decided_by_owner_id = owner.id
    order.updated_at = now
    db.commit()
    return get_owner_order_detail(db, owner, order.id)


def reject_order_by_owner(
    db: Session, owner: RestaurantOwner, order_id: str, reason: str
) -> OwnerOrderResponse:
    """Reject a pending (PLACED) order belonging to the owner's restaurant with a required reason."""
    cleaned_reason = (reason or "").strip()
    if len(cleaned_reason) < 3:
        raise AppError(
            message="Please provide a rejection reason (at least 3 characters).",
            status_code=422,
            code="REJECTION_REASON_REQUIRED",
        )

    order = _get_owned_order_or_forbid(db, owner, order_id)
    if order.status == "REJECTED":
        raise AppError(
            message=f"Order '{order.id}' has already been rejected.",
            status_code=409,
            code="ORDER_ALREADY_DECIDED",
        )
    if order.status in {"ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"}:
        raise AppError(
            message=f"Order '{order.id}' was already accepted (current status: {order.status}) and cannot be rejected.",
            status_code=409,
            code="ORDER_ALREADY_DECIDED",
        )
    if order.status == "CANCELLED":
        raise AppError(
            message=f"Order '{order.id}' was cancelled by the customer and cannot be rejected.",
            status_code=400,
            code="ORDER_CANCELLED",
        )
    if order.status != "PLACED":
        raise AppError(
            message=f"Cannot reject order in '{order.status}' status.",
            status_code=400,
            code="INVALID_STATUS_TRANSITION",
        )

    now = utc_now()
    order.status = "REJECTED"
    order.rejection_reason = cleaned_reason
    order.owner_decision_at = now
    order.decided_by_owner_id = owner.id
    order.updated_at = now
    db.commit()
    return get_owner_order_detail(db, owner, order.id)


def advance_order_by_owner(
    db: Session,
    owner: RestaurantOwner,
    order_id: str,
    target_status: Optional[str] = None,
) -> OwnerOrderResponse:
    """Advance an owned order along PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
    order = _get_owned_order_or_forbid(db, owner, order_id)
    if order.status in TERMINAL_STATUSES:
        raise AppError(
            message=f"Order in terminal status '{order.status}' cannot transition further.",
            status_code=400,
            code="INVALID_STATUS_TRANSITION",
        )

    expected_next = NEXT_STATUS_MAP.get(order.status)
    if target_status is not None:
        normalized_target = target_status.strip().upper()
        if normalized_target == order.status:
            raise AppError(
                message=f"Order '{order.id}' is already in '{order.status}' status.",
                status_code=409,
                code="DUPLICATE_STATUS_UPDATE",
                details={"current_status": order.status, "expected_next": expected_next},
            )
        if normalized_target != expected_next:
            raise AppError(
                message=(
                    f"Invalid status transition from '{order.status}' to '{normalized_target}'. "
                    f"Expected next status: '{expected_next}'."
                ),
                status_code=400,
                code="INVALID_STATUS_TRANSITION",
                details={"current_status": order.status, "expected_next": expected_next},
            )

    now = utc_now()
    if order.status == "PLACED" and expected_next == "ACCEPTED":
        order.owner_decision_at = now
        order.decided_by_owner_id = owner.id

    order.status = expected_next
    order.updated_at = now
    db.commit()
    return get_owner_order_detail(db, owner, order.id)


def seed_demo_owners(db: Session) -> Tuple[int, int]:
    """Idempotently create demo restaurant owner accounts without altering existing data.

    Returns (created_count, skipped_count).
    """
    created = 0
    skipped = 0
    for spec in DEMO_OWNERS:
        rest = db.scalar(select(Restaurant).where(Restaurant.id == spec["restaurant_id"]))
        if not rest:
            skipped += 1
            continue
        existing = db.scalar(
            select(RestaurantOwner).where(RestaurantOwner.email == spec["email"].lower())
        )
        if existing:
            skipped += 1
            continue
        db.add(
            RestaurantOwner(
                name=spec["name"],
                email=spec["email"].lower(),
                hashed_password=hash_password(spec["password"]),
                restaurant_id=spec["restaurant_id"],
                is_active=True,
                email_verified=True,
                approval_status="APPROVED",
                is_primary_owner=True,
                is_demo_account=True,
            )
        )
        created += 1

    if created:
        db.commit()
    return created, skipped


def seed_all_restaurant_owners(
    db: Session,
    default_password: str = "Owner@123",
) -> Tuple[int, int]:
    """Idempotently ensure every restaurant in the database has a DEV/DEMO owner account.

    - Preserves all existing owner accounts and their passwords untouched.
    - Marks newly created seed accounts with `is_demo_account=True` so real owners can
      claim their restaurant through verified First Time Registration + Admin approval.
    """
    existing_rest_ids = set(db.scalars(select(RestaurantOwner.restaurant_id)).all())
    existing_emails = {e.lower() for e in db.scalars(select(RestaurantOwner.email)).all()}
    restaurants = db.scalars(select(Restaurant).order_by(Restaurant.id.asc())).all()

    created = 0
    skipped = 0
    for rest in restaurants:
        email = f"owner.{rest.id.strip().lower()}@twiggygenie.demo"
        if rest.id in existing_rest_ids or email in existing_emails:
            skipped += 1
            continue
        db.add(
            RestaurantOwner(
                name=f"{rest.name} Owner",
                email=email,
                hashed_password=hash_password(default_password),
                restaurant_id=rest.id,
                is_active=True,
                email_verified=True,
                approval_status="APPROVED",
                is_primary_owner=True,
                is_demo_account=True,
                token_version=1,
            )
        )
        existing_rest_ids.add(rest.id)
        existing_emails.add(email)
        created += 1

    if created:
        db.commit()
    return created, skipped


# ============================================================================
# Admin Authentication & Owner Registration Approval / Migration Service
# ============================================================================


def _serialize_admin_owner_item(owner: RestaurantOwner) -> AdminOwnerRegistrationItem:
    rest = owner.restaurant
    return AdminOwnerRegistrationItem(
        id=owner.id,
        name=owner.name,
        email=owner.email,
        restaurant_id=owner.restaurant_id,
        restaurant_name=rest.name if rest else owner.restaurant_id,
        restaurant_city=rest.city if rest else "",
        email_verified=bool(owner.email_verified),
        verified_email=owner.verified_email,
        email_locked_at=ensure_utc(owner.email_locked_at) if owner.email_locked_at else None,
        approval_status=owner.approval_status or "APPROVED",
        is_active=bool(owner.is_active),
        is_primary_owner=bool(owner.is_primary_owner),
        is_demo_account=bool(owner.is_demo_account),
        admin_notes=owner.admin_notes,
        reviewed_at=ensure_utc(owner.reviewed_at) if owner.reviewed_at else None,
        created_at=ensure_utc(owner.created_at),
    )


def authenticate_admin(payload: AdminLoginRequest, client_ip: str = "unknown") -> Tuple[str, str]:
    """Authenticate Admin strictly against environment-configured ADMIN_EMAIL / ADMIN_PASSWORD."""
    settings = get_settings()
    if not settings.is_admin_configured:
        raise AppError(
            message="Admin portal is not configured yet. Set ADMIN_EMAIL and ADMIN_PASSWORD in backend/.env.",
            status_code=503,
            code="ADMIN_NOT_CONFIGURED",
        )

    rate_key = f"admin-login:{client_ip}"
    admin_login_ip_limiter.assert_not_limited(
        rate_key,
        message="Too many failed Admin login attempts. Please wait before trying again.",
    )

    email_ok = secrets.compare_digest(
        payload.email.strip().lower(),
        settings.ADMIN_EMAIL.strip().lower(),
    )
    pw_ok = secrets.compare_digest(payload.password, settings.ADMIN_PASSWORD)
    if not (email_ok and pw_ok):
        admin_login_ip_limiter.record_failure(rate_key)
        raise AppError(
            message="Invalid Admin email or password.",
            status_code=401,
            code="INVALID_CREDENTIALS",
        )

    admin_login_ip_limiter.reset_key(rate_key)
    token = create_access_token(
        user_id=0,
        email=settings.ADMIN_EMAIL.strip().lower(),
        is_eval_user=False,
        role="admin",
    )
    return settings.ADMIN_EMAIL.strip().lower(), token


def list_owner_registrations_for_admin(
    db: Session,
    status_filter: Optional[str] = "pending",
) -> List[AdminOwnerRegistrationItem]:
    """List owner registrations for Admin review filtered by lifecycle bucket."""
    stmt = (
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .order_by(RestaurantOwner.created_at.desc(), RestaurantOwner.id.desc())
    )
    flt = (status_filter or "pending").strip().lower()
    if flt == "pending":
        stmt = stmt.where(RestaurantOwner.approval_status == "PENDING_ADMIN_APPROVAL")
    elif flt == "unverified":
        stmt = stmt.where(RestaurantOwner.approval_status == "PENDING_EMAIL_VERIFICATION")
    elif flt == "approved":
        stmt = stmt.where(
            RestaurantOwner.approval_status == "APPROVED",
            RestaurantOwner.is_demo_account.is_(False),
        )
    elif flt == "rejected":
        stmt = stmt.where(RestaurantOwner.approval_status == "REJECTED")
    elif flt == "demo":
        stmt = stmt.where(RestaurantOwner.is_demo_account.is_(True))

    rows = db.scalars(stmt).all()
    return [_serialize_admin_owner_item(o) for o in rows]


def approve_owner_registration(
    db: Session,
    owner_id: int,
    note: Optional[str] = None,
) -> AdminOwnerRegistrationItem:
    """Approve a verified owner registration and atomically activate primary ownership.

    If a legacy demo owner existed for the same restaurant, it is deactivated (never deleted)
    so historical orders and `decided_by_owner_id` references remain 100% intact.
    """
    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner registration #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )
    if not owner.email_verified:
        raise AppError(
            message="Cannot approve registration before the applicant verifies their email.",
            status_code=400,
            code="EMAIL_NOT_VERIFIED",
        )
    if owner.approval_status == "APPROVED":
        raise AppError(
            message="This owner registration is already approved.",
            status_code=409,
            code="ALREADY_APPROVED",
        )
    if owner.approval_status != "PENDING_ADMIN_APPROVAL":
        raise AppError(
            message=f"Registration in status '{owner.approval_status}' cannot be approved.",
            status_code=400,
            code="INVALID_APPROVAL_STATE",
        )

    # Check no other real approved primary owner already holds this restaurant
    other_real = db.scalar(
        select(RestaurantOwner).where(
            RestaurantOwner.restaurant_id == owner.restaurant_id,
            RestaurantOwner.id != owner.id,
            RestaurantOwner.approval_status == "APPROVED",
            RestaurantOwner.is_active.is_(True),
            RestaurantOwner.is_demo_account.is_(False),
        )
    )
    if other_real:
        raise AppError(
            message="This restaurant already has another approved primary owner.",
            status_code=409,
            code="RESTAURANT_ALREADY_CLAIMED",
        )

    now = utc_now()
    # Safely deactivate any legacy demo owners for this restaurant (preserve rows & FK history!)
    legacy_demos = db.scalars(
        select(RestaurantOwner).where(
            RestaurantOwner.restaurant_id == owner.restaurant_id,
            RestaurantOwner.id != owner.id,
            RestaurantOwner.is_demo_account.is_(True),
        )
    ).all()
    for demo in legacy_demos:
        demo.is_active = False
        demo.is_primary_owner = False
        demo.token_version = int(demo.token_version or 1) + 1
        demo.updated_at = now

    owner.approval_status = "APPROVED"
    owner.is_active = True
    owner.is_primary_owner = True
    owner.admin_notes = (note or "").strip() or None
    owner.reviewed_at = now
    owner.updated_at = now
    db.commit()
    db.refresh(owner)

    if get_settings().is_email_configured:
        rlabel = (
            f"{owner.restaurant.name} ({owner.restaurant_id})"
            if owner.restaurant
            else owner.restaurant_id
        )
        send_owner_status_email(owner.email, owner.name, rlabel, approved=True, notes=owner.admin_notes)

    return _serialize_admin_owner_item(owner)


def reject_owner_registration(
    db: Session,
    owner_id: int,
    reason: str,
) -> AdminOwnerRegistrationItem:
    """Reject a pending owner registration with a mandatory reason."""
    cleaned_reason = (reason or "").strip()
    if len(cleaned_reason) < 3:
        raise AppError(
            message="Please provide a rejection reason (at least 3 characters).",
            status_code=422,
            code="REJECTION_REASON_REQUIRED",
        )

    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner registration #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )
    if owner.approval_status == "APPROVED":
        raise AppError(
            message="Cannot reject an already approved owner account.",
            status_code=409,
            code="ALREADY_APPROVED",
        )
    if owner.approval_status == "REJECTED":
        raise AppError(
            message="This owner registration is already rejected.",
            status_code=409,
            code="ALREADY_REJECTED",
        )

    now = utc_now()
    owner.approval_status = "REJECTED"
    owner.is_active = False
    owner.is_primary_owner = False
    owner.admin_notes = cleaned_reason
    owner.reviewed_at = now
    owner.updated_at = now
    db.commit()
    db.refresh(owner)

    if get_settings().is_email_configured:
        rlabel = (
            f"{owner.restaurant.name} ({owner.restaurant_id})"
            if owner.restaurant
            else owner.restaurant_id
        )
        send_owner_status_email(
            owner.email, owner.name, rlabel, approved=False, notes=cleaned_reason
        )

    return _serialize_admin_owner_item(owner)


def invite_owner_password_setup(db: Session, owner_id: int) -> str:
    """Migration helper: issue a single-use password-setup link for an existing/demo owner."""
    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner account #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )
    _raw_token, reset_url = issue_owner_reset_token(db, owner, requested_ip="admin-invite")
    settings = get_settings()
    if settings.is_email_configured:
        sent = send_owner_password_reset_email(owner.email, owner.name, reset_url)
        if sent:
            return f"Password-setup invite sent to {owner.email}."
    return (
        "Password-setup token created, but SMTP is not configured so no email was sent. "
        f"In development, run: python backend/scripts/dev_issue_owner_reset.py {owner.email}"
    )


def _invalidate_open_email_change_requests(db: Session, owner_id: int) -> None:
    rows = db.scalars(
        select(OwnerEmailChangeRequest).where(
            OwnerEmailChangeRequest.owner_id == owner_id,
            OwnerEmailChangeRequest.used_at.is_(None),
            OwnerEmailChangeRequest.is_invalidated.is_(False),
        )
    ).all()
    for row in rows:
        row.is_invalidated = True


def request_admin_owner_email_change(
    db: Session,
    owner_id: int,
    new_email: str,
    reason: str,
    admin_email: str,
) -> AdminEmailChangeResponse:
    """Admin-only: initiate a verified email identity change with OTP sent to new_email."""
    cleaned_new = new_email.strip().lower()
    cleaned_reason = (reason or "").strip()
    if len(cleaned_reason) < 5:
        raise AppError(
            message="Please provide a clear reason (at least 5 characters) for the email change.",
            status_code=422,
            code="REASON_REQUIRED",
        )

    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner account #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )

    old_email = (owner.verified_email or owner.email).strip().lower()
    if cleaned_new == old_email:
        raise AppError(
            message="The new email address must be different from the current registered email.",
            status_code=400,
            code="SAME_EMAIL",
        )

    conflict = db.scalar(
        select(RestaurantOwner).where(
            RestaurantOwner.id != owner.id,
            func.lower(func.coalesce(RestaurantOwner.verified_email, RestaurantOwner.email))
            == cleaned_new,
        )
    )
    if conflict:
        raise AppError(
            message="Another owner account is already registered with that email address.",
            status_code=409,
            code="EMAIL_ALREADY_EXISTS",
        )

    _invalidate_open_email_change_requests(db, owner.id)
    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    settings = get_settings()
    now = utc_now()
    expires_at = now + timedelta(minutes=settings.OWNER_OTP_TTL_MINUTES)

    db.add(
        OwnerEmailChangeRequest(
            owner_id=owner.id,
            old_email=old_email,
            new_email=cleaned_new,
            otp_hash=_hash_reset_token(f"email-change:{owner.id}:{otp_code}"),
            attempts=0,
            reason=cleaned_reason,
            requested_by_admin_email=admin_email.strip().lower(),
            expires_at=expires_at,
            used_at=None,
            is_invalidated=False,
            created_at=now,
        )
    )
    db.commit()

    email_sent = False
    smtp_err: Optional[str] = None
    if settings.is_email_configured:
        rlabel = (
            f"{owner.restaurant.name} ({owner.restaurant_id})"
            if owner.restaurant
            else owner.restaurant_id
        )
        email_sent, smtp_err = send_owner_email_change_otp_email(
            to_email=cleaned_new,
            owner_name=owner.name,
            restaurant_label=rlabel,
            otp_code=otp_code,
        )

    if email_sent:
        return AdminEmailChangeResponse(
            message=(
                f"Verification OTP sent to {cleaned_new} "
                f"(valid for {settings.OWNER_OTP_TTL_MINUTES} minutes). "
                "Confirm the OTP to finalize the email change."
            ),
            owner_id=owner.id,
            old_email=old_email,
            new_email=cleaned_new,
            email_configured=True,
            delivery_notice=None,
        )

    return AdminEmailChangeResponse(
        message="Email change request recorded, but OTP email was not delivered.",
        owner_id=owner.id,
        old_email=old_email,
        new_email=cleaned_new,
        email_configured=False,
        delivery_notice=smtp_err
        or "SMTP is not configured on the server. No OTP email was sent.",
    )


def confirm_admin_owner_email_change(
    db: Session,
    owner_id: int,
    otp_code: str,
    admin_email: str,
) -> AdminEmailAuditLogItem:
    """Admin-only: confirm OTP, atomically update locked email, revoke sessions, and write audit log."""
    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner account #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )

    req = db.scalar(
        select(OwnerEmailChangeRequest)
        .where(
            OwnerEmailChangeRequest.owner_id == owner.id,
            OwnerEmailChangeRequest.used_at.is_(None),
            OwnerEmailChangeRequest.is_invalidated.is_(False),
        )
        .order_by(OwnerEmailChangeRequest.created_at.desc(), OwnerEmailChangeRequest.id.desc())
        .limit(1)
    )
    if not req:
        raise AppError(
            message="No pending email change request found for this owner.",
            status_code=404,
            code="NO_PENDING_EMAIL_CHANGE",
        )

    now = utc_now()
    if ensure_utc(req.expires_at) <= now:
        req.is_invalidated = True
        db.commit()
        raise AppError(
            message="This email change OTP has expired. Please initiate a new request.",
            status_code=400,
            code="VERIFICATION_EXPIRED",
        )

    expected_hash = _hash_reset_token(f"email-change:{owner.id}:{(otp_code or '').strip()}")
    if not secrets.compare_digest(req.otp_hash, expected_hash):
        req.attempts = int(req.attempts or 0) + 1
        if req.attempts >= MAX_OTP_ATTEMPTS:
            req.is_invalidated = True
        db.commit()
        raise AppError(
            message="Invalid email change OTP.",
            status_code=400,
            code="INVALID_VERIFICATION_OTP",
        )

    old_email = (owner.verified_email or owner.email).strip().lower()
    new_email = req.new_email.strip().lower()
    owner.email = new_email
    owner.verified_email = new_email
    owner.email_verified = True
    owner.email_locked_at = now
    owner.token_version = int(owner.token_version or 1) + 1
    owner.updated_at = now
    req.used_at = now
    req.is_invalidated = True
    _invalidate_open_email_change_requests(db, owner.id)

    audit = OwnerEmailAuditLog(
        owner_id=owner.id,
        restaurant_id=owner.restaurant_id,
        old_email=old_email,
        new_email=new_email,
        changed_by_admin_email=admin_email.strip().lower(),
        reason=req.reason,
        verified_at=now,
        created_at=now,
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)

    return AdminEmailAuditLogItem(
        id=audit.id,
        owner_id=audit.owner_id,
        restaurant_id=audit.restaurant_id,
        old_email=audit.old_email,
        new_email=audit.new_email,
        changed_by_admin_email=audit.changed_by_admin_email,
        reason=audit.reason,
        verified_at=ensure_utc(audit.verified_at),
        created_at=ensure_utc(audit.created_at),
    )


def list_owner_email_audit_logs(
    db: Session,
    owner_id: int,
) -> List[AdminEmailAuditLogItem]:
    """Return immutable email-change audit history for a restaurant owner."""
    rows = db.scalars(
        select(OwnerEmailAuditLog)
        .where(OwnerEmailAuditLog.owner_id == owner_id)
        .order_by(OwnerEmailAuditLog.created_at.desc(), OwnerEmailAuditLog.id.desc())
    ).all()
    return [
        AdminEmailAuditLogItem(
            id=r.id,
            owner_id=r.owner_id,
            restaurant_id=r.restaurant_id,
            old_email=r.old_email,
            new_email=r.new_email,
            changed_by_admin_email=r.changed_by_admin_email,
            reason=r.reason,
            verified_at=ensure_utc(r.verified_at),
            created_at=ensure_utc(r.created_at),
        )
        for r in rows
    ]


def get_admin_dashboard_stats(db: Session) -> AdminDashboardStatsResponse:
    """Compute real-time aggregate metrics for the Admin Dashboard."""
    total_restaurants = int(db.scalar(select(func.count(Restaurant.id))) or 0)
    owners = db.scalars(select(RestaurantOwner)).all()

    real_owners = [o for o in owners if not o.is_demo_account]
    legacy_demo = [o for o in owners if o.is_demo_account]

    pending_email = sum(
        1 for o in real_owners if o.approval_status == "PENDING_EMAIL_VERIFICATION"
    )
    # Only verified owners appear in Pending Admin Approval
    pending_admin = sum(
        1
        for o in real_owners
        if o.approval_status == "PENDING_ADMIN_APPROVAL" and o.email_verified
    )
    approved = sum(1 for o in real_owners if o.approval_status == "APPROVED")
    rejected = sum(1 for o in real_owners if o.approval_status == "REJECTED")
    suspended = sum(
        1 for o in real_owners if o.approval_status == "APPROVED" and not o.is_active
    )

    return AdminDashboardStatsResponse(
        total_restaurants=total_restaurants,
        total_registered_owners=len(real_owners),
        pending_email_verification=pending_email,
        pending_admin_approval=pending_admin,
        approved_owners=approved,
        rejected_owners=rejected,
        legacy_demo_owners=len(legacy_demo),
        suspended_owners=suspended,
    )


def get_admin_owner_detail(db: Session, owner_id: int) -> AdminOwnerRegistrationItem:
    """Return full non-sensitive registration details for a single owner."""
    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner account #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )
    return _serialize_admin_owner_item(owner)


def list_all_owners_for_admin(
    db: Session,
    status_filter: Optional[str] = "all",
    search: Optional[str] = None,
    include_demo: bool = True,
) -> List[AdminOwnerRegistrationItem]:
    """List all restaurant owners with optional status filter, demo toggle, and search."""
    stmt = (
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .order_by(RestaurantOwner.is_demo_account.asc(), RestaurantOwner.created_at.desc())
    )
    if not include_demo:
        stmt = stmt.where(RestaurantOwner.is_demo_account.is_(False))

    flt = (status_filter or "all").strip().lower()
    if flt == "pending":
        stmt = stmt.where(
            RestaurantOwner.approval_status == "PENDING_ADMIN_APPROVAL",
            RestaurantOwner.email_verified.is_(True),
        )
    elif flt == "unverified":
        stmt = stmt.where(RestaurantOwner.approval_status == "PENDING_EMAIL_VERIFICATION")
    elif flt == "approved":
        stmt = stmt.where(RestaurantOwner.approval_status == "APPROVED")
    elif flt == "rejected":
        stmt = stmt.where(RestaurantOwner.approval_status == "REJECTED")
    elif flt == "suspended":
        stmt = stmt.where(
            RestaurantOwner.approval_status == "APPROVED",
            RestaurantOwner.is_active.is_(False),
        )
    elif flt == "demo":
        stmt = stmt.where(RestaurantOwner.is_demo_account.is_(True))

    rows = db.scalars(stmt).all()
    if search and search.strip():
        q = search.strip().lower()
        rows = [
            o
            for o in rows
            if q in (o.name or "").lower()
            or q in (o.email or "").lower()
            or q in (o.restaurant_id or "").lower()
            or q in ((o.restaurant.name if o.restaurant else "") or "").lower()
        ]
    return [_serialize_admin_owner_item(o) for o in rows]


def suspend_owner_account(
    db: Session,
    owner_id: int,
    reason: Optional[str] = None,
) -> AdminOwnerRegistrationItem:
    """Suspend an approved owner account and revoke all active sessions immediately."""
    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner account #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )
    if not owner.is_active:
        raise AppError(
            message="This owner account is already inactive/suspended.",
            status_code=409,
            code="ALREADY_SUSPENDED",
        )

    owner.is_active = False
    owner.token_version = int(owner.token_version or 1) + 1
    if reason and reason.strip():
        owner.admin_notes = f"Suspended: {reason.strip()}"
    owner.updated_at = utc_now()
    db.commit()
    db.refresh(owner)
    return _serialize_admin_owner_item(owner)


def reactivate_owner_account(
    db: Session,
    owner_id: int,
    note: Optional[str] = None,
) -> AdminOwnerRegistrationItem:
    """Reactivate a suspended owner account (never bypasses email verification or approval)."""
    owner = db.scalar(
        select(RestaurantOwner)
        .options(joinedload(RestaurantOwner.restaurant))
        .where(RestaurantOwner.id == owner_id)
    )
    if not owner:
        raise AppError(
            message=f"Owner account #{owner_id} not found.",
            status_code=404,
            code="OWNER_NOT_FOUND",
        )
    if not owner.email_verified:
        raise AppError(
            message="Cannot activate an account whose email address is not verified.",
            status_code=400,
            code="EMAIL_NOT_VERIFIED",
        )
    if owner.approval_status != "APPROVED":
        raise AppError(
            message="Only APPROVED owner accounts can be reactivated.",
            status_code=400,
            code="INVALID_APPROVAL_STATE",
        )
    if owner.is_active:
        raise AppError(
            message="This owner account is already active.",
            status_code=409,
            code="ALREADY_ACTIVE",
        )

    # Ensure no other active non-demo primary owner holds the same restaurant
    if not owner.is_demo_account:
        conflict = db.scalar(
            select(RestaurantOwner).where(
                RestaurantOwner.restaurant_id == owner.restaurant_id,
                RestaurantOwner.id != owner.id,
                RestaurantOwner.approval_status == "APPROVED",
                RestaurantOwner.is_active.is_(True),
                RestaurantOwner.is_demo_account.is_(False),
            )
        )
        if conflict:
            raise AppError(
                message="Another active primary owner already owns this restaurant.",
                status_code=409,
                code="RESTAURANT_ALREADY_CLAIMED",
            )

    owner.is_active = True
    if note and note.strip():
        owner.admin_notes = f"Reactivated: {note.strip()}"
    owner.updated_at = utc_now()
    db.commit()
    db.refresh(owner)
    return _serialize_admin_owner_item(owner)


def list_admin_email_change_requests(
    db: Session,
    pending_only: bool = True,
) -> List[AdminEmailChangeRequestItem]:
    """List Admin-initiated owner email-change requests (never exposes OTP hashes)."""
    stmt = (
        select(OwnerEmailChangeRequest)
        .options(joinedload(OwnerEmailChangeRequest.owner).joinedload(RestaurantOwner.restaurant))
        .order_by(OwnerEmailChangeRequest.created_at.desc(), OwnerEmailChangeRequest.id.desc())
    )
    if pending_only:
        stmt = stmt.where(
            OwnerEmailChangeRequest.used_at.is_(None),
            OwnerEmailChangeRequest.is_invalidated.is_(False),
        )
    rows = db.scalars(stmt).all()
    return [
        AdminEmailChangeRequestItem(
            id=r.id,
            owner_id=r.owner_id,
            owner_name=r.owner.name if r.owner else "",
            restaurant_id=r.owner.restaurant_id if r.owner else "",
            restaurant_name=(
                r.owner.restaurant.name if (r.owner and r.owner.restaurant) else ""
            ),
            old_email=r.old_email,
            new_email=r.new_email,
            reason=r.reason,
            requested_by_admin_email=r.requested_by_admin_email,
            expires_at=ensure_utc(r.expires_at),
            used_at=ensure_utc(r.used_at) if r.used_at else None,
            is_invalidated=bool(r.is_invalidated),
            created_at=ensure_utc(r.created_at),
        )
        for r in rows
    ]
