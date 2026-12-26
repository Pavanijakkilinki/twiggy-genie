"""Gmail / standard SMTP email sender for Restaurant Owner OTP, verification, and resets.

Security guarantees:
- Credentials are read solely from backend environment settings (never hardcoded).
- Never logs OTP codes, reset tokens, verification URLs, or SMTP passwords.
- Never reports success unless SMTP delivery actually completed without error.
- HTML-escapes all dynamic text interpolated into HTML email templates.
"""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

BREVO_EMAIL_API_URL = "https://api.brevo.com/v3/smtp/email"


def _extract_body_parts(msg: EmailMessage) -> tuple[str, str]:
    """Extract plain-text and HTML bodies from an EmailMessage."""
    plain_part = msg.get_body(preferencelist=("plain",))
    html_part = msg.get_body(preferencelist=("html",))
    text_content = plain_part.get_content() if plain_part is not None else ""
    html_content = html_part.get_content() if html_part is not None else ""
    if not text_content and not html_content:
        text_content = str(msg.get_content() or "")
    return text_content, html_content


def _send_via_brevo(msg: EmailMessage, purpose: str) -> tuple[bool, str | None]:
    """Send an EmailMessage using Brevo's HTTPS Transactional Email API.

    Uses `api-key` HTTP header. Never logs API keys, OTPs, reset links, or secrets.
    """
    settings = get_settings()
    api_key = (settings.BREVO_API_KEY or "").strip()
    sender_email = (settings.BREVO_SENDER_EMAIL or "").strip()
    sender_name = (settings.BREVO_SENDER_NAME or "Twiggy Genie").strip() or "Twiggy Genie"
    to_email = str(msg["To"] or "").strip()
    subject = str(msg["Subject"] or "").strip()
    text_content, html_content = _extract_body_parts(msg)

    payload: dict = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to_email}],
        "subject": subject,
    }
    if html_content:
        payload["htmlContent"] = html_content
    if text_content:
        payload["textContent"] = text_content

    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "api-key": api_key,
    }

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(BREVO_EMAIL_API_URL, headers=headers, json=payload)
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        logger.error("Brevo API delivery failed for %s email (%s)", purpose, type(exc).__name__)
        return (
            False,
            "Could not deliver the email right now due to an email API connection error. Please try again.",
        )

    if 200 <= resp.status_code < 300:
        logger.info("Brevo %s email accepted by API (HTTP %d)", purpose, resp.status_code)
        return True, None

    if resp.status_code in (401, 403):
        logger.error(
            "Brevo API authentication failed for %s email (HTTP %d)", purpose, resp.status_code
        )
        return (
            False,
            "Email service authentication failed. Verify BREVO_API_KEY and transactional email permissions.",
        )

    logger.error("Brevo API rejected %s email (HTTP %d)", purpose, resp.status_code)
    return (
        False,
        f"Email service rejected the delivery request (HTTP {resp.status_code}). Please try again.",
    )


def _send_email_message(msg: EmailMessage, purpose: str) -> tuple[bool, str | None]:
    """Send an EmailMessage via Brevo HTTPS API (preferred) or SMTP fallback.

    Returns (sent_ok, safe_error_reason). Never logs or returns secrets/OTPs.
    """
    settings = get_settings()
    if settings.is_brevo_configured:
        return _send_via_brevo(msg, purpose=purpose)

    if not settings.is_smtp_configured:
        return False, "Email delivery is not configured on the server."

    host = settings.SMTP_HOST.strip()
    port = int(settings.SMTP_PORT)
    username = (settings.SMTP_USERNAME or "").strip()
    # Gmail displays 16-char App Passwords in 4-char groups; remove spaces safely.
    password = (settings.SMTP_PASSWORD or "").replace(" ", "").strip()
    tls_context = ssl.create_default_context()

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=15, context=tls_context) as server:
                server.ehlo()
                if username and password:
                    server.login(username, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.ehlo()
                if settings.SMTP_USE_TLS:
                    server.starttls(context=tls_context)
                    server.ehlo()
                if username and password:
                    server.login(username, password)
                server.send_message(msg)
        logger.info("SMTP %s email accepted by server", purpose)
        return True, None
    except smtplib.SMTPAuthenticationError:
        logger.error("SMTP authentication failed while sending %s email", purpose)
        return (
            False,
            "Email server authentication failed. For Gmail, verify SMTP_USERNAME and use a 16-character App Password.",
        )
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        logger.error("SMTP delivery failed for %s email (%s)", purpose, type(exc).__name__)
        return (
            False,
            "Could not deliver the email right now due to an SMTP connection error. Please try again.",
        )


def _format_from_header() -> str:
    settings = get_settings()
    if settings.is_brevo_configured:
        name = (settings.BREVO_SENDER_NAME or "Twiggy Genie").strip() or "Twiggy Genie"
        return f"{name} <{settings.BREVO_SENDER_EMAIL.strip()}>"
    sender = settings.effective_smtp_from_email
    return f"Twiggy Genie Partner <{sender}>" if "<" not in sender else sender


def send_owner_password_reset_email(to_email: str, owner_name: str, reset_url: str) -> bool:
    """Send a password reset email with plain-text + HTML body."""
    settings = get_settings()
    if not settings.is_email_configured:
        return False

    ttl = settings.OWNER_RESET_TOKEN_TTL_MINUTES
    safe_name = html.escape(owner_name)
    safe_url = html.escape(reset_url, quote=True)

    msg = EmailMessage()
    msg["Subject"] = "Twiggy Genie Partner — Reset Your Password"
    msg["From"] = _format_from_header()
    msg["To"] = to_email.strip()
    msg.set_content(
        f"Hello {owner_name},\n\n"
        "We received a request to reset your Twiggy Genie Restaurant Owner password.\n\n"
        f"Use the link below within {ttl} minutes to set a new password:\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email — your password will remain unchanged.\n\n"
        "— Twiggy Genie Partner Portal"
    )
    msg.add_alternative(
        f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f5f5f4;font-family:Arial,Helvetica,sans-serif;color:#1c1917;">
    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e7e5e4;">
      <tr>
        <td style="background:linear-gradient(135deg,#f97316,#f59e0b);padding:24px 28px;color:#ffffff;">
          <div style="font-size:20px;font-weight:800;">Twiggy Genie Partner</div>
          <div style="font-size:12px;opacity:0.9;margin-top:4px;">Password Reset Request</div>
        </td>
      </tr>
      <tr>
        <td style="padding:28px;">
          <p style="margin:0 0 14px;font-size:15px;">Hello <strong>{safe_name}</strong>,</p>
          <p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#44403c;">
            We received a request to reset your Restaurant Owner password. Click the button below
            within <strong>{ttl} minutes</strong> to choose a new password.
          </p>
          <p style="margin:0 0 24px;text-align:center;">
            <a href="{safe_url}" style="display:inline-block;background:#f97316;color:#ffffff;text-decoration:none;font-weight:700;font-size:14px;padding:12px 28px;border-radius:10px;">
              Reset Password
            </a>
          </p>
          <p style="margin:0;font-size:12px;line-height:1.5;color:#78716c;">
            If you did not request this, you can safely ignore this email — your password will remain unchanged.
          </p>
        </td>
      </tr>
    </table>
  </body>
</html>
""",
        subtype="html",
    )

    ok, _err = _send_email_message(msg, purpose="password_reset")
    return ok


def send_owner_verification_email_with_status(
    to_email: str,
    owner_name: str,
    restaurant_label: str,
    otp_code: str,
    verify_url: str,
) -> tuple[bool, str | None]:
    """Send a professional HTML + plain-text 6-digit OTP & verification link email.

    Returns (sent_ok, safe_error_reason). Never logs OTPs, tokens, or email secrets.
    """
    settings = get_settings()
    if not settings.is_email_configured:
        return False, "Email delivery is not configured on the server."

    ttl = settings.OWNER_OTP_TTL_MINUTES
    safe_name = html.escape(owner_name)
    safe_restaurant = html.escape(restaurant_label)
    safe_otp = html.escape(otp_code)
    safe_url = html.escape(verify_url, quote=True)

    msg = EmailMessage()
    msg["Subject"] = "Twiggy Genie Partner — Verify Your Email (OTP Inside)"
    msg["From"] = _format_from_header()
    msg["To"] = to_email.strip()
    msg.set_content(
        f"Hello {owner_name},\n\n"
        f"Thank you for registering as the owner of {restaurant_label} on Twiggy Genie.\n\n"
        f"Your 6-digit verification OTP (valid for {ttl} minutes):\n"
        f"    {otp_code}\n\n"
        "Or verify using this secure link:\n"
        f"{verify_url}\n\n"
        "After verifying your email, an Admin will review and approve your ownership claim "
        "before your account is activated.\n\n"
        "If you did not submit this registration, please ignore this email.\n\n"
        "— Twiggy Genie Partner Portal"
    )
    msg.add_alternative(
        f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f5f5f4;font-family:Arial,Helvetica,sans-serif;color:#1c1917;">
    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e7e5e4;">
      <tr>
        <td style="background:linear-gradient(135deg,#f97316,#f59e0b);padding:24px 28px;color:#ffffff;">
          <div style="font-size:20px;font-weight:800;letter-spacing:-0.2px;">Twiggy Genie Partner</div>
          <div style="font-size:12px;opacity:0.92;margin-top:4px;">Restaurant Owner Email Verification</div>
        </td>
      </tr>
      <tr>
        <td style="padding:28px;">
          <p style="margin:0 0 12px;font-size:15px;">Hello <strong>{safe_name}</strong>,</p>
          <p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#44403c;">
            Thank you for submitting a restaurant owner registration for
            <strong>{safe_restaurant}</strong>. Enter the 6-digit verification code below to
            confirm your email address:
          </p>
          <div style="margin:0 0 18px;background:#fff7ed;border:1px solid #fed7aa;border-radius:12px;padding:18px;text-align:center;">
            <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:1.2px;color:#c2410c;margin-bottom:6px;">
              Your Verification OTP
            </div>
            <div style="font-size:32px;font-weight:800;letter-spacing:10px;color:#1c1917;font-family:'Courier New',monospace;">
              {safe_otp}
            </div>
            <div style="font-size:12px;color:#78716c;margin-top:8px;">
              Valid for <strong>{ttl} minutes</strong> · Single-use code
            </div>
          </div>
          <p style="margin:0 0 18px;text-align:center;">
            <a href="{safe_url}" style="display:inline-block;background:#16a34a;color:#ffffff;text-decoration:none;font-weight:700;font-size:13px;padding:11px 24px;border-radius:10px;">
              Or Click to Verify Email
            </a>
          </p>
          <p style="margin:0 0 10px;font-size:13px;line-height:1.5;color:#44403c;">
            Once verified, your registration moves to <strong>Admin Approval</strong> before your
            account is activated.
          </p>
          <p style="margin:0;font-size:12px;line-height:1.5;color:#78716c;">
            Do not share this OTP with anyone. If you did not request this registration, you can
            safely ignore this email.
          </p>
        </td>
      </tr>
      <tr>
        <td style="background:#fafaf9;padding:14px 28px;border-top:1px solid #e7e5e4;font-size:11px;color:#78716c;">
          Twiggy Genie Partner Portal · Automated verification email
        </td>
      </tr>
    </table>
  </body>
</html>
""",
        subtype="html",
    )

    return _send_email_message(msg, purpose="owner_verification")


def send_owner_verification_email(
    to_email: str,
    owner_name: str,
    restaurant_label: str,
    otp_code: str,
    verify_url: str,
) -> bool:
    """Boolean wrapper around send_owner_verification_email_with_status."""
    ok, _err = send_owner_verification_email_with_status(
        to_email=to_email,
        owner_name=owner_name,
        restaurant_label=restaurant_label,
        otp_code=otp_code,
        verify_url=verify_url,
    )
    return ok


def send_owner_status_email(
    to_email: str,
    owner_name: str,
    restaurant_label: str,
    approved: bool,
    notes: str | None = None,
) -> bool:
    """Notify an owner when Admin approves or rejects their registration (if email configured)."""
    settings = get_settings()
    if not settings.is_email_configured:
        return False

    status_word = "Approved" if approved else "Rejected"
    login_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/owner/login"
    safe_name = html.escape(owner_name)
    safe_restaurant = html.escape(restaurant_label)
    safe_notes = html.escape(notes or "")
    safe_login = html.escape(login_url, quote=True)

    msg = EmailMessage()
    msg["Subject"] = f"Twiggy Genie Partner — Registration {status_word}"
    msg["From"] = _format_from_header()
    msg["To"] = to_email.strip()

    if approved:
        msg.set_content(
            f"Hello {owner_name},\n\n"
            f"Your owner registration for {restaurant_label} has been approved!\n"
            "You can now sign in to the Restaurant Owner Portal using your registered email "
            "and the password you created.\n\n"
            f"{login_url}\n\n"
            "— Twiggy Genie Partner Portal"
        )
        msg.add_alternative(
            f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f5f5f4;font-family:Arial,Helvetica,sans-serif;color:#1c1917;">
    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e7e5e4;">
      <tr><td style="background:#16a34a;padding:22px 28px;color:#fff;font-size:19px;font-weight:800;">Registration Approved</td></tr>
      <tr><td style="padding:26px 28px;">
        <p style="margin:0 0 12px;font-size:15px;">Hello <strong>{safe_name}</strong>,</p>
        <p style="margin:0 0 20px;font-size:14px;color:#44403c;line-height:1.6;">
          Your owner registration for <strong>{safe_restaurant}</strong> has been approved by Admin.
          Sign in using your registered email and self-created password.
        </p>
        <p style="margin:0;text-align:center;">
          <a href="{safe_login}" style="display:inline-block;background:#f97316;color:#fff;text-decoration:none;font-weight:700;padding:11px 26px;border-radius:10px;font-size:14px;">Open Partner Portal</a>
        </p>
      </td></tr>
    </table>
  </body>
</html>
""",
            subtype="html",
        )
    else:
        reason_text = f"\nReason: {notes}\n" if notes else "\n"
        msg.set_content(
            f"Hello {owner_name},\n\n"
            f"Your owner registration for {restaurant_label} could not be approved at this time."
            f"{reason_text}\n"
            "If you believe this is an error, please contact Twiggy Genie support.\n\n"
            "— Twiggy Genie Partner Portal"
        )
        reason_html = f'<p style="margin:0 0 16px;font-size:13px;background:#fef2f2;border:1px solid #fecaca;padding:12px;border-radius:8px;color:#991b1b;"><strong>Reason:</strong> {safe_notes}</p>' if notes else ""
        msg.add_alternative(
            f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f5f5f4;font-family:Arial,Helvetica,sans-serif;color:#1c1917;">
    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e7e5e4;">
      <tr><td style="background:#dc2626;padding:22px 28px;color:#fff;font-size:19px;font-weight:800;">Registration Not Approved</td></tr>
      <tr><td style="padding:26px 28px;">
        <p style="margin:0 0 12px;font-size:15px;">Hello <strong>{safe_name}</strong>,</p>
        <p style="margin:0 0 16px;font-size:14px;color:#44403c;line-height:1.6;">
          Your owner registration for <strong>{safe_restaurant}</strong> could not be approved at this time.
        </p>
        {reason_html}
        <p style="margin:0;font-size:12px;color:#78716c;">If you believe this is an error, please contact Twiggy Genie support.</p>
      </td></tr>
    </table>
  </body>
</html>
""",
            subtype="html",
        )

    ok, _err = _send_email_message(msg, purpose="owner_status")
    return ok


def send_owner_email_change_otp_email(
    to_email: str,
    owner_name: str,
    restaurant_label: str,
    otp_code: str,
) -> tuple[bool, str | None]:
    """Send a 6-digit OTP to verify a new email during an Admin-authorized email change."""
    settings = get_settings()
    if not settings.is_email_configured:
        return False, "Email delivery is not configured on the server."

    ttl = settings.OWNER_OTP_TTL_MINUTES
    safe_name = html.escape(owner_name)
    safe_restaurant = html.escape(restaurant_label)
    safe_otp = html.escape(otp_code)

    msg = EmailMessage()
    msg["Subject"] = "Twiggy Genie Partner — Verify Your New Email Address"
    msg["From"] = _format_from_header()
    msg["To"] = to_email.strip()
    msg.set_content(
        f"Hello {owner_name},\n\n"
        f"An Admin has initiated an email identity change for {restaurant_label}.\n\n"
        f"Your 6-digit verification OTP (valid for {ttl} minutes):\n"
        f"    {otp_code}\n\n"
        "If you did not request this email change, do not share this code and contact Admin support.\n\n"
        "— Twiggy Genie Partner Portal"
    )
    msg.add_alternative(
        f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:24px;background:#f5f5f4;font-family:Arial,Helvetica,sans-serif;color:#1c1917;">
    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e7e5e4;">
      <tr><td style="background:linear-gradient(135deg,#f97316,#f59e0b);padding:22px 28px;color:#fff;font-size:19px;font-weight:800;">Verify New Login Email</td></tr>
      <tr><td style="padding:26px 28px;">
        <p style="margin:0 0 12px;font-size:15px;">Hello <strong>{safe_name}</strong>,</p>
        <p style="margin:0 0 18px;font-size:14px;color:#44403c;line-height:1.6;">
          An authorized Admin initiated a login email update for <strong>{safe_restaurant}</strong>.
          Provide this 6-digit code to complete verification:
        </p>
        <div style="margin:0 0 18px;background:#fff7ed;border:1px solid #fed7aa;border-radius:12px;padding:18px;text-align:center;">
          <div style="font-size:32px;font-weight:800;letter-spacing:10px;color:#1c1917;font-family:'Courier New',monospace;">{safe_otp}</div>
          <div style="font-size:12px;color:#78716c;margin-top:8px;">Valid for <strong>{ttl} minutes</strong> · Single-use code</div>
        </div>
        <p style="margin:0;font-size:12px;color:#78716c;">If you did not request this change, ignore this email and contact Admin support.</p>
      </td></tr>
    </table>
  </body>
</html>
""",
        subtype="html",
    )
    return _send_email_message(msg, purpose="owner_email_change")
