"""Transactional email through Brevo's HTTP API. Unconfigured, messages go to the server log instead."""

import html
import logging

import httpx

from app.core.config import settings

log = logging.getLogger("bahi.mail")


def configured() -> bool:
    return bool(settings.BREVO_API_KEY and settings.MAIL_FROM)


def send(to: str, subject: str, text: str, action: tuple[str, str] | None = None) -> bool:
    """Send one email. Returns whether it went. Failures are logged here, never shown to the user."""
    if not configured():
        link = f"\n{action[0]}: {action[1]}" if action else ""
        log.warning(
            "Email is not set up (BREVO_API_KEY, MAIL_FROM). Would send to %s: %s\n%s%s",
            to,
            subject,
            text,
            link,
        )
        return False
    body = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n"))
    if action:
        label, url = action
        body += (
            f'<p><a href="{html.escape(url)}" style="background:#0f766e;color:#fff;padding:10px 18px;'
            f'border-radius:6px;text-decoration:none;display:inline-block">{html.escape(label)}</a></p>'
            f'<p style="color:#64748b;font-size:12px">Or open this link: {html.escape(url)}</p>'
        )
    try:
        r = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.BREVO_API_KEY, "accept": "application/json"},
            json={
                "sender": {"name": settings.MAIL_FROM_NAME, "email": settings.MAIL_FROM},
                "to": [{"email": to}],
                "subject": subject,
                "htmlContent": f'<div style="font-family:system-ui,sans-serif;font-size:15px">{body}</div>',
                "textContent": text + (f"\n\n{action[0]}: {action[1]}" if action else ""),
            },
            timeout=15,
        )
        r.raise_for_status()
        return True
    except httpx.HTTPError as e:
        detail = e.response.text[:300] if isinstance(e, httpx.HTTPStatusError) else str(e)
        log.error("Sending %r to %s failed: %s", subject, to, detail)
        return False


# These take plain values: they run as background tasks (app/routers/auth/tasks.py), outside any request.
def send_reset(email: str, name: str, token: str) -> bool:
    url = f"{settings.APP_URL}/reset-password?token={token}"
    return send(
        email,
        "Reset your Bahi password",
        f"Hi {name},\n\nSomeone (hopefully you) asked to reset the password for your Bahi account. "
        "The link works once, for 30 minutes.\n\nIf it wasn't you, ignore this email; your password stays the same.",
        ("Choose a new password", url),
    )


def send_verify(email: str, name: str, token: str) -> bool:
    url = f"{settings.APP_URL}/verify-email?token={token}"
    return send(
        email,
        "Confirm your email for Bahi",
        f"Hi {name},\n\nPlease confirm this is your email address, so you can always get back into your "
        "account if you forget your password.",
        ("Confirm my email", url),
    )
