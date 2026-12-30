"""SMTP fallback sender (used when Resend is down or not configured).

Blocking `smtplib` work runs in `asyncio.to_thread`. SSL on port 465, STARTTLS otherwise.
"""
from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from ..config import get_settings
from .resend_client import UNSUBSCRIBE_TOKEN_HEADER, EmailSendError, SendResult, build_list_unsubscribe

log = logging.getLogger("services.smtp")

SMTP_TIMEOUT = 30


def _build_message(
    *,
    to: str,
    subject: str,
    html: str,
    text: str,
    from_email: str,
    from_name: str,
    reply_to: str | None,
    headers: dict[str, str] | None,
) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    domain = from_email.rsplit("@", 1)[-1] if "@" in from_email else None
    msg["Message-ID"] = make_msgid(domain=domain)
    if reply_to:
        msg["Reply-To"] = reply_to

    hdrs = dict(headers or {})
    token = hdrs.pop(UNSUBSCRIBE_TOKEN_HEADER, None)
    hdrs.setdefault("List-Unsubscribe", build_list_unsubscribe(reply_to or from_email, token))
    if token:
        hdrs.setdefault("List-Unsubscribe-Post", "List-Unsubscribe=One-Click")
    for k, v in hdrs.items():
        if k.lower() in {"from", "to", "subject", "date", "message-id", "reply-to"}:
            continue
        msg[k] = v

    msg.set_content(text or "")
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def _send_blocking(msg: EmailMessage) -> None:
    s = get_settings()
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=SMTP_TIMEOUT, context=ctx) as server:
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=SMTP_TIMEOUT) as server:
            server.ehlo()
            server.starttls(context=ctx)
            server.ehlo()
            if s.smtp_user:
                server.login(s.smtp_user, s.smtp_password)
            server.send_message(msg)


async def send_smtp(
    *,
    to: str,
    subject: str,
    html: str,
    text: str,
    from_email: str,
    from_name: str,
    reply_to: str | None = None,
    headers: dict[str, str] | None = None,
) -> SendResult:
    """Send a multipart/alternative email via SMTP. Returns the generated Message-ID as `id`.

    Raises `EmailSendError` when SMTP is not configured or the server rejects the message.
    """
    s = get_settings()
    if not s.smtp_host:
        raise EmailSendError("SMTP fallback unavailable: SMTP_HOST not configured")

    msg = _build_message(to=to, subject=subject, html=html, text=text, from_email=from_email, from_name=from_name,
                         reply_to=reply_to, headers=headers)
    message_id = str(msg["Message-ID"])

    if s.dry_run:
        fake_id = f"dry_{uuid.uuid4().hex[:16]}"
        log.info("[dry_run] would send SMTP email to=%s subject=%r via %s:%s id=%s", to, subject, s.smtp_host, s.smtp_port, fake_id)
        return SendResult(id=fake_id, provider="smtp", status="dry_run")

    try:
        await asyncio.to_thread(_send_blocking, msg)
    except (smtplib.SMTPException, OSError) as exc:
        log.error("smtp send failed to=%s: %s", to, exc)
        raise EmailSendError(f"SMTP send failed: {exc}") from exc

    log.info("smtp email sent to=%s subject=%r id=%s", to, subject, message_id)
    return SendResult(id=message_id, provider="smtp", status="sent")
