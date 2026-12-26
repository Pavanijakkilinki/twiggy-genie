"""Admin Portal routes for reviewing and approving restaurant owner registrations."""

from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.deps import get_current_admin
from app.schemas.common import MessageResponse
from app.schemas.owner import (
    AdminAuthResponse,
    AdminDashboardStatsResponse,
    AdminEmailAuditLogItem,
    AdminEmailChangeConfirmRequest,
    AdminEmailChangeRequest,
    AdminEmailChangeRequestItem,
    AdminEmailChangeResponse,
    AdminLoginRequest,
    AdminOwnerRegistrationItem,
    AdminOwnerReviewRequest,
    AdminProfileResponse,
)
from app.services.owner_service import (
    approve_owner_registration,
    authenticate_admin,
    confirm_admin_owner_email_change,
    get_admin_dashboard_stats,
    get_admin_owner_detail,
    invite_owner_password_setup,
    list_admin_email_change_requests,
    list_all_owners_for_admin,
    list_owner_email_audit_logs,
    list_owner_registrations_for_admin,
    reactivate_owner_account,
    reject_owner_registration,
    request_admin_owner_email_change,
    suspend_owner_account,
)

router = APIRouter(prefix="/api/admin", tags=["Admin"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/auth/login", response_model=AdminAuthResponse)
def admin_login(
    payload: AdminLoginRequest,
    request: Request,
) -> AdminAuthResponse:
    """Authenticate an Admin using environment-configured credentials."""
    email, token = authenticate_admin(payload, client_ip=_client_ip(request))
    return AdminAuthResponse(access_token=token, email=email, role="admin")


@router.get("/auth/me", response_model=AdminProfileResponse)
def admin_me(
    admin: dict = Depends(get_current_admin),
) -> AdminProfileResponse:
    """Return the authenticated Admin profile."""
    return AdminProfileResponse(email=str(admin.get("email") or ""), role="admin")


@router.get("/stats", response_model=AdminDashboardStatsResponse)
def admin_dashboard_stats(
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminDashboardStatsResponse:
    """Return aggregate statistics for the Admin Dashboard."""
    return get_admin_dashboard_stats(db)


@router.get("/owner-registrations", response_model=List[AdminOwnerRegistrationItem])
def admin_list_owner_registrations(
    status: Optional[str] = Query(
        default="pending",
        description="Filter: pending | unverified | approved | rejected | demo | all",
    ),
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> List[AdminOwnerRegistrationItem]:
    """List restaurant owner registration requests for Admin review."""
    return list_owner_registrations_for_admin(db, status_filter=status)


@router.post(
    "/owner-registrations/{owner_id}/approve",
    response_model=AdminOwnerRegistrationItem,
)
def admin_approve_owner(
    owner_id: int,
    payload: Optional[AdminOwnerReviewRequest] = Body(default=None),
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminOwnerRegistrationItem:
    """Approve a verified owner registration and activate primary ownership."""
    note = payload.reason if payload else None
    return approve_owner_registration(db, owner_id=owner_id, note=note)


@router.post(
    "/owner-registrations/{owner_id}/reject",
    response_model=AdminOwnerRegistrationItem,
)
def admin_reject_owner(
    owner_id: int,
    payload: AdminOwnerReviewRequest,
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminOwnerRegistrationItem:
    """Reject a restaurant owner registration with a required reason."""
    return reject_owner_registration(db, owner_id=owner_id, reason=payload.reason or "")


@router.post("/owners/{owner_id}/invite-password-setup", response_model=MessageResponse)
def admin_invite_owner_migration(
    owner_id: int,
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Issue a single-use password-setup link for an existing/demo owner migration."""
    msg = invite_owner_password_setup(db, owner_id=owner_id)
    return MessageResponse(message=msg)


@router.post(
    "/owners/{owner_id}/email-change/request",
    response_model=AdminEmailChangeResponse,
)
def admin_request_owner_email_change(
    owner_id: int,
    payload: AdminEmailChangeRequest,
    admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminEmailChangeResponse:
    """Initiate an Admin-authorized owner email identity change (sends OTP to new email)."""
    return request_admin_owner_email_change(
        db,
        owner_id=owner_id,
        new_email=payload.new_email,
        reason=payload.reason,
        admin_email=str(admin.get("email") or "admin"),
    )


@router.post(
    "/owners/{owner_id}/email-change/confirm",
    response_model=AdminEmailAuditLogItem,
)
def admin_confirm_owner_email_change(
    owner_id: int,
    payload: AdminEmailChangeConfirmRequest,
    admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminEmailAuditLogItem:
    """Verify new-email OTP, update locked canonical email, revoke sessions, and write audit log."""
    return confirm_admin_owner_email_change(
        db,
        owner_id=owner_id,
        otp_code=payload.otp,
        admin_email=str(admin.get("email") or "admin"),
    )


@router.get(
    "/owners/{owner_id}/email-audit-logs",
    response_model=List[AdminEmailAuditLogItem],
)
def admin_get_owner_email_audit_logs(
    owner_id: int,
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> List[AdminEmailAuditLogItem]:
    """Return immutable email-change audit history for a restaurant owner."""
    return list_owner_email_audit_logs(db, owner_id=owner_id)


@router.get("/owners", response_model=List[AdminOwnerRegistrationItem])
def admin_list_all_owners(
    status: Optional[str] = Query(default="all"),
    search: Optional[str] = Query(default=None),
    include_demo: bool = Query(default=True),
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> List[AdminOwnerRegistrationItem]:
    """List all restaurant owners with optional status/search filters."""
    return list_all_owners_for_admin(
        db, status_filter=status, search=search, include_demo=include_demo
    )


@router.get("/owners/{owner_id}", response_model=AdminOwnerRegistrationItem)
def admin_get_owner_detail(
    owner_id: int,
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminOwnerRegistrationItem:
    """View details for a single restaurant owner registration/account."""
    return get_admin_owner_detail(db, owner_id=owner_id)


@router.post("/owners/{owner_id}/suspend", response_model=AdminOwnerRegistrationItem)
def admin_suspend_owner(
    owner_id: int,
    payload: Optional[AdminOwnerReviewRequest] = Body(default=None),
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminOwnerRegistrationItem:
    """Suspend an owner account and revoke all active sessions immediately."""
    return suspend_owner_account(db, owner_id=owner_id, reason=payload.reason if payload else None)


@router.post("/owners/{owner_id}/reactivate", response_model=AdminOwnerRegistrationItem)
def admin_reactivate_owner(
    owner_id: int,
    payload: Optional[AdminOwnerReviewRequest] = Body(default=None),
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> AdminOwnerRegistrationItem:
    """Reactivate a suspended, verified, APPROVED owner account."""
    return reactivate_owner_account(
        db, owner_id=owner_id, note=payload.reason if payload else None
    )


@router.get("/email-change-requests", response_model=List[AdminEmailChangeRequestItem])
def admin_list_email_change_requests(
    pending_only: bool = Query(default=True),
    _admin: dict = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> List[AdminEmailChangeRequestItem]:
    """List Admin-initiated owner email-change requests (without OTP hashes)."""
    return list_admin_email_change_requests(db, pending_only=pending_only)
