"""Pydantic schemas for Restaurant Owner authentication and order management."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.schemas.cart import PricingBreakdown
from app.schemas.order import OrderItemResponse


class OwnerCitySummary(BaseModel):
    """City entry shown in Step 1 of the Owner Login selector."""

    city: str
    restaurant_count: int


class OwnerDirectoryRestaurant(BaseModel):
    """Non-sensitive restaurant entry shown in Step 2 of the Owner Login/Register selector."""

    id: str
    name: str
    city: str
    has_active_owner: bool = False
    has_pending_claim: bool = False
    is_demo_only: bool = False


def _validate_strong_password(new_password: str, confirm_password: str) -> None:
    if new_password != confirm_password:
        raise ValueError("Password and confirm password do not match.")
    if not any(c.isupper() for c in new_password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not any(c.islower() for c in new_password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not any(c.isdigit() for c in new_password):
        raise ValueError("Password must include at least one number.")
    if not any(not c.isalnum() for c in new_password):
        raise ValueError("Password must include at least one special character.")


class OwnerRegisterRequest(BaseModel):
    """First-time restaurant owner registration request."""

    restaurant_id: str = Field(min_length=1, max_length=20)
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_passwords(self) -> "OwnerRegisterRequest":
        _validate_strong_password(self.password, self.confirm_password)
        return self


class OwnerRegisterResponse(BaseModel):
    """Response after submitting first-time owner registration (never leaks OTP/tokens)."""

    message: str
    restaurant_id: str
    restaurant_name: str
    email: str
    approval_status: str
    email_verified: bool
    email_configured: bool
    delivery_notice: Optional[str] = None


class OwnerVerifyEmailRequest(BaseModel):
    """Verify owner email using either a 6-digit OTP (+ email) or a verification link token."""

    email: Optional[EmailStr] = None
    otp: Optional[str] = Field(default=None, min_length=6, max_length=6)
    token: Optional[str] = Field(default=None, min_length=16, max_length=256)

    @model_validator(mode="after")
    def require_otp_or_token(self) -> "OwnerVerifyEmailRequest":
        has_token = bool(self.token and self.token.strip())
        has_otp = bool(self.email and self.otp and self.otp.strip().isdigit())
        if not has_token and not has_otp:
            raise ValueError("Provide either a verification token link or both email and 6-digit OTP.")
        return self


class OwnerVerifyEmailResponse(BaseModel):
    """Result returned once owner email is verified (still requires Admin approval)."""

    message: str
    email_verified: bool = True
    approval_status: str = "PENDING_ADMIN_APPROVAL"
    restaurant_id: str
    restaurant_name: str


class OwnerResendVerificationRequest(BaseModel):
    """Request a new email verification OTP/link."""

    email: EmailStr


class OwnerLoginRequest(BaseModel):
    """Login credentials for a restaurant owner.

    `restaurant_id` is an optional convenience/guard field from Step 2 of the
    Owner Login UI. Authorization always uses the authenticated owner's
    database `restaurant_id`, never trusting the client value alone.
    """

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    restaurant_id: Optional[str] = Field(default=None, max_length=20)


class OwnerProfileResponse(BaseModel):
    """Public profile returned for an authenticated restaurant owner."""

    id: int
    name: str
    email: str
    role: str = "owner"
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    restaurant_cuisine: str
    restaurant_is_open: bool
    is_active: bool
    email_verified: bool = True
    verified_email: Optional[str] = None
    email_locked_at: Optional[datetime] = None
    approval_status: str = "APPROVED"
    is_demo_account: bool = False
    created_at: datetime


class OwnerAuthResponse(BaseModel):
    """Response returned upon successful restaurant owner login."""

    access_token: str
    token_type: str = "bearer"
    owner: OwnerProfileResponse


class OwnerOrderCustomer(BaseModel):
    """Customer details shown to the owning restaurant to fulfill an order."""

    id: int
    name: str
    email: str
    city: str


class OwnerOrderResponse(BaseModel):
    """Order representation scoped to the Restaurant Owner Dashboard."""

    id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    confirmation_status: str
    status_message: str
    customer: OwnerOrderCustomer
    items: List[OrderItemResponse]
    pricing: PricingBreakdown
    delivery_address: str
    delivery_city: str
    distance_km: Optional[float] = None
    estimated_prep_minutes: int
    estimated_travel_minutes: int
    estimated_eta_minutes: int
    high_value_confirmed: bool
    cancellation_reason: Optional[str] = None
    rejection_reason: Optional[str] = None
    owner_decision_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class OwnerOrderCounts(BaseModel):
    """Bucket counts powering Restaurant Owner Dashboard tabs."""

    new: int = 0
    accepted: int = 0
    preparing: int = 0
    completed: int = 0
    rejected: int = 0
    cancelled: int = 0
    total: int = 0


class OwnerOrdersListResponse(BaseModel):
    """List of restaurant orders paired with dashboard summary counts."""

    restaurant_id: str
    restaurant_name: str
    counts: OwnerOrderCounts
    orders: List[OwnerOrderResponse]


class RejectOrderRequest(BaseModel):
    """Mandatory rejection reason when a restaurant owner declines an order."""

    reason: str = Field(min_length=3, max_length=300)


class OwnerForgotPasswordRequest(BaseModel):
    """Request to initiate a restaurant owner password reset."""

    email: EmailStr


class OwnerForgotPasswordResponse(BaseModel):
    """Generic non-enumerating response for owner forgot-password requests."""

    message: str
    email_configured: bool
    delivery_notice: Optional[str] = None


class OwnerResetPasswordRequest(BaseModel):
    """Complete a restaurant owner password reset using a single-use token."""

    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_passwords(self) -> "OwnerResetPasswordRequest":
        _validate_strong_password(self.new_password, self.confirm_password)
        return self


class AdminLoginRequest(BaseModel):
    """Admin portal sign-in credentials."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class AdminAuthResponse(BaseModel):
    """JWT returned upon successful Admin login."""

    access_token: str
    token_type: str = "bearer"
    email: str
    role: str = "admin"


class AdminOwnerRegistrationItem(BaseModel):
    """Owner registration record reviewed inside the Admin Approval Portal."""

    id: int
    name: str
    email: str
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    email_verified: bool
    verified_email: Optional[str] = None
    email_locked_at: Optional[datetime] = None
    approval_status: str
    is_active: bool
    is_primary_owner: bool
    is_demo_account: bool
    admin_notes: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime


class AdminOwnerReviewRequest(BaseModel):
    """Optional approval note or required rejection reason."""

    reason: Optional[str] = Field(default=None, max_length=300)


class AdminEmailChangeRequest(BaseModel):
    """Admin request to initiate a verified email identity change for an owner."""

    new_email: EmailStr
    reason: str = Field(min_length=5, max_length=300)


class AdminEmailChangeResponse(BaseModel):
    """Result after initiating an Admin-controlled owner email change."""

    message: str
    owner_id: int
    old_email: str
    new_email: str
    email_configured: bool
    delivery_notice: Optional[str] = None


class AdminEmailChangeConfirmRequest(BaseModel):
    """Confirm an Admin-initiated email change using the OTP sent to the new email."""

    otp: str = Field(min_length=6, max_length=6)


class AdminEmailAuditLogItem(BaseModel):
    """Immutable audit entry for an Admin-authorized owner email change."""

    id: int
    owner_id: int
    restaurant_id: str
    old_email: str
    new_email: str
    changed_by_admin_email: str
    reason: str
    verified_at: datetime
    created_at: datetime


class AdminProfileResponse(BaseModel):
    """Authenticated Admin profile summary."""

    email: str
    role: str = "admin"


class AdminDashboardStatsResponse(BaseModel):
    """Aggregate KPI counts for the Admin Dashboard."""

    total_restaurants: int
    total_registered_owners: int
    pending_email_verification: int
    pending_admin_approval: int
    approved_owners: int
    rejected_owners: int
    legacy_demo_owners: int = 0
    suspended_owners: int = 0


class AdminEmailChangeRequestItem(BaseModel):
    """Pending or completed Admin email-change request summary (never leaks OTP hash)."""

    id: int
    owner_id: int
    owner_name: str
    restaurant_id: str
    restaurant_name: str
    old_email: str
    new_email: str
    reason: str
    requested_by_admin_email: str
    expires_at: datetime
    used_at: Optional[datetime] = None
    is_invalidated: bool
    created_at: datetime

