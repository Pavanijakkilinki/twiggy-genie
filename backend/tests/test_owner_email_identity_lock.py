"""Automated tests for Permanent Email Identity Lock & Admin-controlled email changes."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.owner import OwnerEmailAuditLog, RestaurantOwner
from app.services.owner_service import issue_owner_reset_token
from app.utils.rate_limit import (
    admin_login_ip_limiter,
    owner_forgot_email_limiter,
    owner_forgot_ip_limiter,
    owner_login_ip_limiter,
    owner_register_ip_limiter,
    owner_reset_ip_limiter,
    owner_verify_ip_limiter,
)
from tests.conftest import get_eval_token, make_auth_header


def test_permanent_email_identity_lock_and_admin_email_change_audit(
    client: TestClient, seeded_db: Session, monkeypatch
) -> None:
    """Verify all independent registration, permanent email lock, reset & audit guarantees."""
    for lim in (
        admin_login_ip_limiter,
        owner_login_ip_limiter,
        owner_register_ip_limiter,
        owner_verify_ip_limiter,
        owner_forgot_ip_limiter,
        owner_forgot_email_limiter,
        owner_reset_ip_limiter,
    ):
        lim.clear()

    settings = get_settings()
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "admin@twiggygenie.com")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "SuperAdmin#2026")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "platform.sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "platform.sender@gmail.com")

    sent_otps: list[tuple[str, str]] = []
    reset_sent_to: list[str] = []
    change_otps: list[tuple[str, str]] = []

    monkeypatch.setattr(
        "app.services.owner_service.send_owner_verification_email_with_status",
        lambda to_email, owner_name, restaurant_label, otp_code, verify_url: (
            sent_otps.append((to_email, otp_code)) or (True, None)
        ),
    )
    monkeypatch.setattr(
        "app.services.owner_service.send_owner_password_reset_email",
        lambda to_email, owner_name, reset_url: (reset_sent_to.append(to_email) or True),
    )
    monkeypatch.setattr(
        "app.services.owner_service.send_owner_email_change_otp_email",
        lambda to_email, owner_name, restaurant_label, otp_code: (
            change_otps.append((to_email, otp_code)) or (True, None)
        ),
    )
    monkeypatch.setattr(
        "app.services.owner_service.send_owner_status_email",
        lambda *args, **kwargs: True,
    )

    # 1. Two different restaurants register with two distinct personal emails (Gmail & Outlook)
    reg_a = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R001",
            "full_name": "Anita Sharma",
            "email": "anita.owner@gmail.com",
            "password": "AnitaUnique#2026",
            "confirm_password": "AnitaUnique#2026",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    reg_b = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R003",
            "full_name": "Vikram Rao",
            "email": "vikram.kitchen@outlook.com",
            "password": "VikramUnique!2026",
            "confirm_password": "VikramUnique!2026",
        },
    )
    assert reg_b.status_code == 201, reg_b.text

    # 2. OTPs went to the EXACT personal emails entered (never SMTP sender address)
    assert sent_otps[0][0] == "anita.owner@gmail.com"
    assert sent_otps[1][0] == "vikram.kitchen@outlook.com"
    assert all(to != "platform.sender@gmail.com" for to, _ in sent_otps)
    otp_a, otp_b = sent_otps[0][1], sent_otps[1][1]

    # 3. Cannot log in before email verification
    assert (
        client.post(
            "/api/owner/auth/login",
            json={"email": "anita.owner@gmail.com", "password": "AnitaUnique#2026", "restaurant_id": "R001"},
        ).json()["code"]
        == "EMAIL_NOT_VERIFIED"
    )

    # Verify both emails -> locks canonical verified_email permanently
    assert client.post("/api/owner/auth/verify-email", json={"email": "anita.owner@gmail.com", "otp": otp_a}).status_code == 200
    assert client.post("/api/owner/auth/verify-email", json={"email": "vikram.kitchen@outlook.com", "otp": otp_b}).status_code == 200

    owner_a = seeded_db.scalar(select(RestaurantOwner).where(RestaurantOwner.email == "anita.owner@gmail.com"))
    owner_b = seeded_db.scalar(select(RestaurantOwner).where(RestaurantOwner.email == "vikram.kitchen@outlook.com"))
    seeded_db.refresh(owner_a)
    seeded_db.refresh(owner_b)
    assert owner_a.verified_email == "anita.owner@gmail.com"
    assert owner_a.email_locked_at is not None

    # 4. Cannot log in before Admin approval
    assert (
        client.post(
            "/api/owner/auth/login",
            json={"email": "anita.owner@gmail.com", "password": "AnitaUnique#2026", "restaurant_id": "R001"},
        ).json()["code"]
        == "PENDING_ADMIN_APPROVAL"
    )

    # Admin logs in and approves both
    admin_hdr = make_auth_header(
        client.post(
            "/api/admin/auth/login",
            json={"email": "admin@twiggygenie.com", "password": "SuperAdmin#2026"},
        ).json()["access_token"]
    )
    assert client.post(f"/api/admin/owner-registrations/{owner_a.id}/approve", headers=admin_hdr).status_code == 200
    assert client.post(f"/api/admin/owner-registrations/{owner_b.id}/approve", headers=admin_hdr).status_code == 200

    # 5. Original verified email can log in after approval
    login_a = client.post(
        "/api/owner/auth/login",
        json={"email": "anita.owner@gmail.com", "password": "AnitaUnique#2026", "restaurant_id": "R001"},
    )
    assert login_a.status_code == 200
    hdr_a = make_auth_header(login_a.json()["access_token"])
    assert login_a.json()["owner"]["verified_email"] == "anita.owner@gmail.com"

    login_b = client.post(
        "/api/owner/auth/login",
        json={"email": "vikram.kitchen@outlook.com", "password": "VikramUnique!2026", "restaurant_id": "R003"},
    )
    assert login_b.status_code == 200
    hdr_b = make_auth_header(login_b.json()["access_token"])

    # 6. Different email CANNOT log in to Owner A's account
    assert (
        client.post(
            "/api/owner/auth/login",
            json={"email": "platform.sender@gmail.com", "password": "AnitaUnique#2026", "restaurant_id": "R001"},
        ).status_code
        == 403
    )

    # 7 & 8. Forgot password sends ONLY to original verified email & never changes email
    assert client.post("/api/owner/auth/forgot-password", json={"email": "anita.owner@gmail.com"}).status_code == 200
    assert client.post("/api/owner/auth/forgot-password", json={"email": "platform.sender@gmail.com"}).status_code == 200
    assert reset_sent_to == ["anita.owner@gmail.com"]

    raw_reset, _ = issue_owner_reset_token(seeded_db, owner_a, requested_ip="test")
    assert (
        client.post(
            "/api/owner/auth/reset-password",
            json={
                "token": raw_reset,
                "new_password": "AnitaNewPassword#2027",
                "confirm_password": "AnitaNewPassword#2027",
            },
        ).status_code
        == 200
    )
    seeded_db.refresh(owner_a)
    assert owner_a.verified_email == "anita.owner@gmail.com"
    assert owner_a.email == "anita.owner@gmail.com"
    # Old session revoked
    assert client.get("/api/owner/auth/me", headers=hdr_a).status_code == 401

    # 9 & 10. Duplicate email and restaurant takeover blocked
    assert (
        client.post(
            "/api/owner/auth/register",
            json={
                "restaurant_id": "R002",
                "full_name": "Dup",
                "email": "anita.owner@gmail.com",
                "password": "ValidPassword#2026",
                "confirm_password": "ValidPassword#2026",
            },
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/owner/auth/register",
            json={
                "restaurant_id": "R001",
                "full_name": "Takeover",
                "email": "takeover@yahoo.com",
                "password": "ValidPassword#2026",
                "confirm_password": "ValidPassword#2026",
            },
        ).status_code
        == 409
    )

    # 11. Owner B cannot access Owner A's order
    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    assert client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=cust_hdr).status_code == 200
    cfm = client.post("/api/orders/preview", headers=cust_hdr).json()["confirmation_id"]
    order = client.post("/api/orders", json={"confirmation_id": cfm}, headers=cust_hdr).json()
    assert client.get(f"/api/owner/orders/{order['id']}", headers=hdr_b).status_code == 403

    # 12. Admin-controlled email change: normal owner blocked (403), Admin succeeds with OTP + audit log
    assert (
        client.post(
            f"/api/admin/owners/{owner_a.id}/email-change/request",
            json={"new_email": "anita.new@yahoo.com", "reason": "Owner changed business email"},
            headers=hdr_b,
        ).status_code
        == 403
    )

    req_chg = client.post(
        f"/api/admin/owners/{owner_a.id}/email-change/request",
        json={"new_email": "anita.new@yahoo.com", "reason": "Owner changed business email"},
        headers=admin_hdr,
    )
    assert req_chg.status_code == 200, req_chg.text
    assert change_otps[0][0] == "anita.new@yahoo.com"

    confirm = client.post(
        f"/api/admin/owners/{owner_a.id}/email-change/confirm",
        json={"otp": change_otps[0][1]},
        headers=admin_hdr,
    )
    assert confirm.status_code == 200, confirm.text
    audit = confirm.json()
    assert audit["old_email"] == "anita.owner@gmail.com"
    assert audit["new_email"] == "anita.new@yahoo.com"
    assert audit["changed_by_admin_email"] == "admin@twiggygenie.com"
    assert audit["reason"] == "Owner changed business email"

    # Old email can no longer log in; new verified email can!
    assert (
        client.post(
            "/api/owner/auth/login",
            json={"email": "anita.owner@gmail.com", "password": "AnitaNewPassword#2027", "restaurant_id": "R001"},
        ).status_code
        == 403
    )
    new_login = client.post(
        "/api/owner/auth/login",
        json={"email": "anita.new@yahoo.com", "password": "AnitaNewPassword#2027", "restaurant_id": "R001"},
    )
    assert new_login.status_code == 200

    # Audit log row persisted immutably
    logs = client.get(f"/api/admin/owners/{owner_a.id}/email-audit-logs", headers=admin_hdr).json()
    assert len(logs) == 1
    assert logs[0]["new_email"] == "anita.new@yahoo.com"
    assert seeded_db.scalar(select(OwnerEmailAuditLog).where(OwnerEmailAuditLog.owner_id == owner_a.id)) is not None
