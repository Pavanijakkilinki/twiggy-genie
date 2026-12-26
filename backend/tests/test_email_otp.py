"""Unit and integration tests for Gmail SMTP email OTP delivery."""

from __future__ import annotations

import logging
import smtplib
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.services import email_service
from app.utils.rate_limit import (
    owner_forgot_email_limiter,
    owner_forgot_ip_limiter,
    owner_register_ip_limiter,
)


def test_gmail_smtp_settings_defaults_and_from_fallback() -> None:
    empty_gmail = Settings(
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USERNAME="",
        SMTP_PASSWORD="",
        SMTP_FROM_EMAIL="",
        SMTP_USE_TLS=True,
    )
    assert empty_gmail.is_smtp_configured is False

    partial_gmail = Settings(
        SMTP_HOST="smtp.gmail.com",
        SMTP_USERNAME="owner.sender@gmail.com",
        SMTP_PASSWORD="",
        SMTP_FROM_EMAIL="",
    )
    assert partial_gmail.is_smtp_configured is False

    ready_gmail = Settings(
        SMTP_HOST="smtp.gmail.com",
        SMTP_PORT=587,
        SMTP_USERNAME="owner.sender@gmail.com",
        SMTP_PASSWORD="abcd efgh ijkl mnop",
        SMTP_FROM_EMAIL="",
        SMTP_USE_TLS=True,
    )
    assert ready_gmail.is_smtp_configured is True
    assert ready_gmail.effective_smtp_from_email == "owner.sender@gmail.com"


def test_send_verification_email_builds_html_multipart_and_strips_app_password(
    monkeypatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "")
    monkeypatch.setattr(settings, "SMTP_USE_TLS", True)
    monkeypatch.setattr(settings, "OWNER_OTP_TTL_MINUTES", 15)

    captured: dict = {}
    mock_server = MagicMock()
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_server
    mock_ctx.__exit__.return_value = False

    def fake_smtp(host: str, port: int, timeout: int):
        captured["host"] = host
        captured["port"] = port
        captured["timeout"] = timeout
        return mock_ctx

    def fake_send_message(msg):
        captured["msg"] = msg

    mock_server.send_message.side_effect = fake_send_message
    monkeypatch.setattr(smtplib, "SMTP", fake_smtp)

    ok, err = email_service.send_owner_verification_email_with_status(
        to_email="applicant@example.com",
        owner_name="Priya <script>alert(1)</script>",
        restaurant_label="Chaat Hub 1 & Co (R001)",
        otp_code="482913",
        verify_url="http://localhost:5173/owner/verify-email?token=tok123",
    )

    assert ok is True
    assert err is None
    assert captured["host"] == "smtp.gmail.com"
    assert captured["port"] == 587
    mock_server.starttls.assert_called_once()
    mock_server.login.assert_called_once_with("sender@gmail.com", "abcdefghijklmnop")

    msg = captured["msg"]
    assert msg["To"] == "applicant@example.com"
    assert "sender@gmail.com" in msg["From"]
    assert "Verify Your Email" in msg["Subject"]

    plain_part = msg.get_body(preferencelist=("plain",)).get_content()
    html_part = msg.get_body(preferencelist=("html",)).get_content()
    assert "482913" in plain_part
    assert "15 minutes" in plain_part
    assert "482913" in html_part
    assert "15 minutes" in html_part
    assert "<script>" not in html_part
    assert "&lt;script&gt;" in html_part
    assert "Chaat Hub 1 &amp; Co (R001)" in html_part


def test_send_verification_email_supports_ssl_port_465(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "app-pass-1234-5678")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "sender@gmail.com")

    mock_server = MagicMock()
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_server
    mock_ctx.__exit__.return_value = False
    ssl_mock = MagicMock(return_value=mock_ctx)
    monkeypatch.setattr(smtplib, "SMTP_SSL", ssl_mock)

    ok, err = email_service.send_owner_verification_email_with_status(
        to_email="applicant@example.com",
        owner_name="Arjun",
        restaurant_label="Dosa Express (R002)",
        otp_code="918273",
        verify_url="http://localhost:5173/owner/verify-email?token=abc",
    )

    assert ok is True
    assert err is None
    ssl_mock.assert_called_once()
    mock_server.login.assert_called_once_with("sender@gmail.com", "app-pass-1234-5678")
    mock_server.send_message.assert_called_once()


def test_smtp_errors_do_not_leak_secrets_or_otp(monkeypatch, caplog) -> None:
    settings = get_settings()
    secret_pw = "supersecretapppassword"
    secret_otp = "739204"
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", secret_pw)
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "sender@gmail.com")

    mock_server = MagicMock()
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_server
    mock_ctx.__exit__.return_value = False
    mock_server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Bad credentials")
    monkeypatch.setattr(smtplib, "SMTP", lambda *args, **kwargs: mock_ctx)

    with caplog.at_level(logging.ERROR):
        ok, err = email_service.send_owner_verification_email_with_status(
            to_email="owner@example.com",
            owner_name="Test Owner",
            restaurant_label="Chaat Hub 1 (R001)",
            otp_code=secret_otp,
            verify_url="http://localhost:5173/owner/verify-email?token=secreturltok",
        )

    assert ok is False
    assert err is not None
    assert "App Password" in err
    assert secret_pw not in err
    assert secret_otp not in err
    assert secret_pw not in caplog.text
    assert secret_otp not in caplog.text
    assert "secreturltok" not in caplog.text

    # Connection error handling
    def fail_connect(*args, **kwargs):
        raise OSError("network unreachable")

    monkeypatch.setattr(smtplib, "SMTP", fail_connect)
    ok2, err2 = email_service.send_owner_verification_email_with_status(
        to_email="owner@example.com",
        owner_name="Test Owner",
        restaurant_label="Chaat Hub 1 (R001)",
        otp_code=secret_otp,
        verify_url="http://localhost:5173/owner/verify-email?token=secreturltok",
    )
    assert ok2 is False
    assert err2 is not None
    assert "SMTP connection error" in err2
    assert secret_pw not in err2
    assert secret_otp not in err2


def test_register_and_resend_reflect_real_smtp_delivery_status(
    client: TestClient, seeded_db: Session, monkeypatch
) -> None:
    for lim in (owner_register_ip_limiter, owner_forgot_ip_limiter, owner_forgot_email_limiter):
        lim.clear()

    settings = get_settings()
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "sender@gmail.com")

    # Case 1: SMTP succeeds -> clear success message, email_configured=True, no OTP leaked
    monkeypatch.setattr(
        "app.services.owner_service.send_owner_verification_email_with_status",
        lambda *args, **kwargs: (True, None),
    )
    ok_reg = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R001",
            "full_name": "Kavya Rao",
            "email": "kavya@chaathub.in",
            "password": "KavyaStrong#2026",
            "confirm_password": "KavyaStrong#2026",
        },
    )
    assert ok_reg.status_code == 201, ok_reg.text
    body = ok_reg.json()
    assert body["email_configured"] is True
    assert "A 6-digit verification OTP has been sent to kavya@chaathub.in" in body["message"]
    assert body["delivery_notice"] is None
    assert "otp" not in body

    # Resend succeeds -> 200
    ok_resend = client.post(
        "/api/owner/auth/resend-verification",
        json={"email": "kavya@chaathub.in"},
    )
    assert ok_resend.status_code == 200
    assert ok_resend.json()["email_configured"] is True

    # Case 2: SMTP configured but delivery fails -> honest retry message (NOT "not configured")
    monkeypatch.setattr(
        "app.services.owner_service.send_owner_verification_email_with_status",
        lambda *args, **kwargs: (
            False,
            "Email server authentication failed. For Gmail, verify SMTP_USERNAME and use a 16-character App Password.",
        ),
    )
    fail_reg = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R002",
            "full_name": "Rohan Das",
            "email": "rohan@dosaexpress.in",
            "password": "RohanStrong#2026",
            "confirm_password": "RohanStrong#2026",
        },
    )
    assert fail_reg.status_code == 201, fail_reg.text
    fbody = fail_reg.json()
    assert fbody["email_configured"] is False
    assert "could not deliver" in fbody["message"]
    assert "not configured" not in fbody["delivery_notice"].lower()
    assert "App Password" in fbody["delivery_notice"]

    # Resend fails -> 502 EMAIL_DELIVERY_FAILED
    fail_resend = client.post(
        "/api/owner/auth/resend-verification",
        json={"email": "rohan@dosaexpress.in"},
    )
    assert fail_resend.status_code == 502
    assert fail_resend.json()["code"] == "EMAIL_DELIVERY_FAILED"


def test_otp_resend_invalidates_previous_stores_hash_only_and_enforces_expiry(
    client: TestClient, seeded_db: Session, monkeypatch
) -> None:
    import hashlib
    from datetime import timedelta

    from sqlalchemy import select

    from app.models.owner import OwnerEmailVerification, RestaurantOwner
    from app.utils.security import ensure_utc, utc_now

    for lim in (owner_register_ip_limiter, owner_forgot_ip_limiter, owner_forgot_email_limiter):
        lim.clear()

    settings = get_settings()
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "sender@gmail.com")
    monkeypatch.setattr(settings, "OWNER_OTP_TTL_MINUTES", 15)

    captured_otps: list[str] = []

    def fake_send(to_email, owner_name, restaurant_label, otp_code, verify_url):
        captured_otps.append(otp_code)
        return True, None

    monkeypatch.setattr(
        "app.services.owner_service.send_owner_verification_email_with_status",
        fake_send,
    )

    # 1. Initial registration sends first 6-digit OTP
    reg = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R001",
            "full_name": "Meera Nair",
            "email": "meera@chaathub.in",
            "password": "MeeraStrong#2026",
            "confirm_password": "MeeraStrong#2026",
        },
    )
    assert reg.status_code == 201, reg.text
    assert len(captured_otps) == 1
    first_otp = captured_otps[0]
    assert first_otp.isdigit() and len(first_otp) == 6

    # Duplicate email and duplicate restaurant claim rejected with 409
    dup_email = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R002",
            "full_name": "Meera Dup",
            "email": "meera@chaathub.in",
            "password": "OtherStrong#2026",
            "confirm_password": "OtherStrong#2026",
        },
    )
    assert dup_email.status_code == 409
    assert dup_email.json()["code"] == "EMAIL_ALREADY_EXISTS"

    dup_rest = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R001",
            "full_name": "Other Claimer",
            "email": "other@chaathub.in",
            "password": "OtherStrong#2026",
            "confirm_password": "OtherStrong#2026",
        },
    )
    assert dup_rest.status_code == 409
    assert dup_rest.json()["code"] == "REGISTRATION_PENDING"

    # 2. Resend generates a fresh OTP, invalidates the previous one, and sets 15-min expiry
    resend = client.post(
        "/api/owner/auth/resend-verification",
        json={"email": "meera@chaathub.in"},
    )
    assert resend.status_code == 200
    assert resend.json()["email_configured"] is True
    assert len(captured_otps) == 2
    second_otp = captured_otps[1]
    assert second_otp.isdigit() and len(second_otp) == 6

    owner = seeded_db.scalar(
        select(RestaurantOwner).where(RestaurantOwner.email == "meera@chaathub.in")
    )
    ver_rows = seeded_db.scalars(
        select(OwnerEmailVerification)
        .where(OwnerEmailVerification.owner_id == owner.id)
        .order_by(OwnerEmailVerification.id.asc())
    ).all()
    assert len(ver_rows) == 2
    first_row, second_row = ver_rows[0], ver_rows[1]
    assert first_row.is_invalidated is True
    assert second_row.is_invalidated is False
    assert second_row.otp_hash != second_otp
    assert second_row.otp_hash == hashlib.sha256(
        f"{owner.id}:{second_otp}".encode("utf-8")
    ).hexdigest()
    ttl_seconds = (ensure_utc(second_row.expires_at) - utc_now()).total_seconds()
    assert 13 * 60 < ttl_seconds <= 15 * 60 + 5

    # Old OTP no longer works if different from new OTP
    if first_otp != second_otp:
        old_try = client.post(
            "/api/owner/auth/verify-email",
            json={"email": "meera@chaathub.in", "otp": first_otp},
        )
        assert old_try.status_code == 400

    # 3. Expire the active OTP -> rejected with VERIFICATION_EXPIRED
    second_row.expires_at = utc_now() - timedelta(minutes=1)
    seeded_db.commit()
    expired_try = client.post(
        "/api/owner/auth/verify-email",
        json={"email": "meera@chaathub.in", "otp": second_otp},
    )
    assert expired_try.status_code == 400
    assert expired_try.json()["code"] == "VERIFICATION_EXPIRED"

    # 4. Resend again issues fresh OTP -> verifies cleanly -> PENDING_ADMIN_APPROVAL
    resend2 = client.post(
        "/api/owner/auth/resend-verification",
        json={"email": "meera@chaathub.in"},
    )
    assert resend2.status_code == 200
    third_otp = captured_otps[2]
    ver_ok = client.post(
        "/api/owner/auth/verify-email",
        json={"email": "meera@chaathub.in", "otp": third_otp},
    )
    assert ver_ok.status_code == 200
    assert ver_ok.json()["email_verified"] is True
    assert ver_ok.json()["approval_status"] == "PENDING_ADMIN_APPROVAL"

    # 5. Rejected unverified owner must NOT be sent a new verification OTP on resend
    reg_rej = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R002",
            "full_name": "Blocked User",
            "email": "blocked@dosa.in",
            "password": "BlockedStrong#2026",
            "confirm_password": "BlockedStrong#2026",
        },
    )
    assert reg_rej.status_code == 201
    rej_owner = seeded_db.scalar(
        select(RestaurantOwner).where(RestaurantOwner.email == "blocked@dosa.in")
    )
    rej_owner.approval_status = "REJECTED"
    seeded_db.commit()

    before_count = len(captured_otps)
    rej_resend = client.post(
        "/api/owner/auth/resend-verification",
        json={"email": "blocked@dosa.in"},
    )
    assert rej_resend.status_code == 200
    assert len(captured_otps) == before_count


def test_brevo_https_api_sends_otp_and_takes_priority_over_smtp(monkeypatch, caplog) -> None:
    import httpx

    settings = get_settings()
    fake_key = "xkeysib-" + "k" * 32
    monkeypatch.setattr(settings, "BREVO_API_KEY", fake_key)
    monkeypatch.setattr(settings, "BREVO_SENDER_EMAIL", "verified.sender@gmail.com")
    monkeypatch.setattr(settings, "BREVO_SENDER_NAME", "Twiggy Genie")
    # Also set SMTP to prove Brevo HTTPS API is preferred over SMTP on Railway
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_USERNAME", "smtp.user@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "abcdefghijklmnop")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "smtp.user@gmail.com")

    assert settings.is_brevo_configured is True
    assert settings.is_email_configured is True

    captured: dict = {}

    def fake_post(self, url: str, *, headers=None, json=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return httpx.Response(201, json={"messageId": "<msg-123@brevo>"})

    def fail_smtp(*args, **kwargs):
        raise AssertionError("SMTP must NOT be called when Brevo is configured")

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    monkeypatch.setattr(smtplib, "SMTP", fail_smtp)

    with caplog.at_level(logging.INFO):
        ok, err = email_service.send_owner_verification_email_with_status(
            to_email="owner.target@gmail.com",
            owner_name="Vamsi",
            restaurant_label="Chaat Hub 1 (R001)",
            otp_code="654321",
            verify_url="https://example.up.railway.app/owner/verify-email?token=tok",
        )

    assert ok is True
    assert err is None
    assert captured["url"] == "https://api.brevo.com/v3/smtp/email"
    assert captured["headers"]["api-key"] == fake_key
    assert captured["json"]["sender"] == {
        "name": "Twiggy Genie",
        "email": "verified.sender@gmail.com",
    }
    assert captured["json"]["to"] == [{"email": "owner.target@gmail.com"}]
    assert "654321" in captured["json"]["htmlContent"]
    assert "654321" in captured["json"]["textContent"]
    assert "Brevo owner_verification email accepted by API" in caplog.text
    assert fake_key not in caplog.text
    assert "654321" not in caplog.text


def test_brevo_api_errors_do_not_leak_secrets_or_otp(monkeypatch, caplog) -> None:
    import httpx

    settings = get_settings()
    fake_key = "xkeysib-" + "z" * 32
    secret_otp = "884422"
    monkeypatch.setattr(settings, "BREVO_API_KEY", fake_key)
    monkeypatch.setattr(settings, "BREVO_SENDER_EMAIL", "verified.sender@gmail.com")
    monkeypatch.setattr(settings, "BREVO_SENDER_NAME", "Twiggy Genie")

    # 401 auth failure
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, **kwargs: httpx.Response(401, json={"message": "Key not found"}),
    )
    with caplog.at_level(logging.ERROR):
        ok, err = email_service.send_owner_verification_email_with_status(
            to_email="owner.target@gmail.com",
            owner_name="Vamsi",
            restaurant_label="Chaat Hub 1 (R001)",
            otp_code=secret_otp,
            verify_url="https://example.up.railway.app/owner/verify-email?token=sec",
        )
    assert ok is False
    assert err is not None
    assert "BREVO_API_KEY" in err
    assert fake_key not in err
    assert secret_otp not in err
    assert fake_key not in caplog.text
    assert secret_otp not in caplog.text

    # 500 provider error
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, **kwargs: httpx.Response(500, json={"message": "Server error"}),
    )
    ok2, err2 = email_service.send_owner_verification_email_with_status(
        to_email="owner.target@gmail.com",
        owner_name="Vamsi",
        restaurant_label="Chaat Hub 1 (R001)",
        otp_code=secret_otp,
        verify_url="https://example.up.railway.app/owner/verify-email?token=sec",
    )
    assert ok2 is False
    assert "HTTP 500" in (err2 or "")

    # Network error
    def boom(self, url, **kwargs):
        raise httpx.ConnectError("connection reset")

    monkeypatch.setattr(httpx.Client, "post", boom)
    ok3, err3 = email_service.send_owner_verification_email_with_status(
        to_email="owner.target@gmail.com",
        owner_name="Vamsi",
        restaurant_label="Chaat Hub 1 (R001)",
        otp_code=secret_otp,
        verify_url="https://example.up.railway.app/owner/verify-email?token=sec",
    )
    assert ok3 is False
    assert "connection error" in (err3 or "").lower()
    assert fake_key not in (err3 or "")
    assert secret_otp not in (err3 or "")
