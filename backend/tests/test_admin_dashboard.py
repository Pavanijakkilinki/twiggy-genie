"""Automated tests for the Admin Dashboard, stats, owner lifecycle & authorization."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.owner import RestaurantOwner
from app.utils.rate_limit import (
    admin_login_ip_limiter,
    owner_login_ip_limiter,
    owner_register_ip_limiter,
    owner_verify_ip_limiter,
)
from tests.conftest import get_eval_token, make_auth_header


def test_admin_dashboard_auth_stats_approvals_suspend_and_isolation(
    client: TestClient, seeded_db: Session, monkeypatch
) -> None:
    for lim in (
        admin_login_ip_limiter,
        owner_login_ip_limiter,
        owner_register_ip_limiter,
        owner_verify_ip_limiter,
    ):
        lim.clear()

    settings = get_settings()
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "admin@twiggygenie.com")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "SuperAdmin#2026")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "sender@gmail.com")

    sent_otps: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "app.services.owner_service.send_owner_verification_email_with_status",
        lambda to_email, owner_name, restaurant_label, otp_code, verify_url: (
            sent_otps.append((to_email, otp_code)) or (True, None)
        ),
    )
    monkeypatch.setattr(
        "app.services.owner_service.send_owner_status_email",
        lambda *args, **kwargs: True,
    )

    # 1. Unauthorized / customer tokens MUST be rejected from all Admin endpoints
    assert client.get("/api/admin/stats").status_code == 401
    assert client.get("/api/admin/auth/me").status_code == 401
    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    assert client.get("/api/admin/stats", headers=cust_hdr).status_code == 403
    assert client.get("/api/admin/owners", headers=cust_hdr).status_code == 403
    assert client.get("/api/admin/email-change-requests", headers=cust_hdr).status_code == 403

    # 2. Invalid Admin credentials rejected; valid login succeeds
    assert (
        client.post(
            "/api/admin/auth/login",
            json={"email": "admin@twiggygenie.com", "password": "wrong"},
        ).status_code
        == 401
    )
    admin_res = client.post(
        "/api/admin/auth/login",
        json={"email": "admin@twiggygenie.com", "password": "SuperAdmin#2026"},
    )
    assert admin_res.status_code == 200
    admin_hdr = make_auth_header(admin_res.json()["access_token"])
    assert client.get("/api/admin/auth/me", headers=admin_hdr).json()["role"] == "admin"

    # 3. Register owner A (R001, unverified) and owner B (R003, will verify)
    assert (
        client.post(
            "/api/owner/auth/register",
            json={
                "restaurant_id": "R001",
                "full_name": "Unverified Owner",
                "email": "unver.owner@gmail.com",
                "password": "StrongPassword#1",
                "confirm_password": "StrongPassword#1",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/owner/auth/register",
            json={
                "restaurant_id": "R003",
                "full_name": "Verified Owner",
                "email": "ver.owner@outlook.com",
                "password": "StrongPassword#2",
                "confirm_password": "StrongPassword#2",
            },
        ).status_code
        == 201
    )

    owner_a = seeded_db.scalar(
        select(RestaurantOwner).where(RestaurantOwner.email == "unver.owner@gmail.com")
    )
    owner_b = seeded_db.scalar(
        select(RestaurantOwner).where(RestaurantOwner.email == "ver.owner@outlook.com")
    )

    # Unverified owner CANNOT be approved
    unver_app = client.post(
        f"/api/admin/owner-registrations/{owner_a.id}/approve",
        headers=admin_hdr,
    )
    assert unver_app.status_code == 400
    assert unver_app.json()["code"] == "EMAIL_NOT_VERIFIED"

    # Verify Owner B's email
    otp_b = sent_otps[1][1]
    assert (
        client.post(
            "/api/owner/auth/verify-email",
            json={"email": "ver.owner@outlook.com", "otp": otp_b},
        ).status_code
        == 200
    )

    # 4. Dashboard stats reflect exact counts; pending table shows ONLY verified owner B
    stats = client.get("/api/admin/stats", headers=admin_hdr).json()
    assert stats["total_restaurants"] == 3
    assert stats["total_registered_owners"] == 2
    assert stats["pending_email_verification"] == 1
    assert stats["pending_admin_approval"] == 1
    assert stats["approved_owners"] == 0
    assert stats["rejected_owners"] == 0

    pending_rows = client.get(
        "/api/admin/owner-registrations?status=pending", headers=admin_hdr
    ).json()
    assert [r["email"] for r in pending_rows] == ["ver.owner@outlook.com"]

    # Detail endpoint works
    detail = client.get(f"/api/admin/owners/{owner_b.id}", headers=admin_hdr)
    assert detail.status_code == 200
    assert detail.json()["verified_email"] == "ver.owner@outlook.com"

    # 5. Approve Owner B -> can log in; Owner B CANNOT access Admin APIs
    app_b = client.post(
        f"/api/admin/owner-registrations/{owner_b.id}/approve",
        json={"reason": "Confirmed owner"},
        headers=admin_hdr,
    )
    assert app_b.status_code == 200
    assert app_b.json()["approval_status"] == "APPROVED"

    login_b = client.post(
        "/api/owner/auth/login",
        json={
            "email": "ver.owner@outlook.com",
            "password": "StrongPassword#2",
            "restaurant_id": "R003",
        },
    )
    assert login_b.status_code == 200
    hdr_b = make_auth_header(login_b.json()["access_token"])
    assert client.get("/api/admin/stats", headers=hdr_b).status_code == 403

    # 6. Suspend revokes Owner B's active session; Reactivate restores login
    susp = client.post(
        f"/api/admin/owners/{owner_b.id}/suspend",
        json={"reason": "Temporary review"},
        headers=admin_hdr,
    )
    assert susp.status_code == 200
    assert susp.json()["is_active"] is False
    assert client.get("/api/owner/auth/me", headers=hdr_b).status_code == 401

    react = client.post(
        f"/api/admin/owners/{owner_b.id}/reactivate",
        json={"reason": "Review cleared"},
        headers=admin_hdr,
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True
    assert (
        client.post(
            "/api/owner/auth/login",
            json={
                "email": "ver.owner@outlook.com",
                "password": "StrongPassword#2",
                "restaurant_id": "R003",
            },
        ).status_code
        == 200
    )

    # 7. Reject Owner A with required reason -> login blocked & record preserved
    rej_a = client.post(
        f"/api/admin/owner-registrations/{owner_a.id}/reject",
        json={"reason": "Unverified ownership"},
        headers=admin_hdr,
    )
    assert rej_a.status_code == 200
    assert rej_a.json()["approval_status"] == "REJECTED"
    assert (
        client.post(
            "/api/owner/auth/login",
            json={
                "email": "unver.owner@gmail.com",
                "password": "StrongPassword#1",
                "restaurant_id": "R001",
            },
        ).status_code
        == 403
    )

    # Reactivating a REJECTED / unverified owner is strictly forbidden
    assert (
        client.post(f"/api/admin/owners/{owner_a.id}/reactivate", headers=admin_hdr).status_code
        == 400
    )

    # Final stats check & email-change list endpoint
    final_stats = client.get("/api/admin/stats", headers=admin_hdr).json()
    assert final_stats["approved_owners"] == 1
    assert final_stats["rejected_owners"] == 1
    assert client.get("/api/admin/email-change-requests", headers=admin_hdr).status_code == 200
