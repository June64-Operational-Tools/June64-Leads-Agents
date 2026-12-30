"""IMAP inbox reader: fetch unseen replies when Resend inbound webhooks are not in use.

Blocking `imaplib` work runs in `asyncio.to_thread`. Messages are parsed with the stdlib `email`
package and marked as seen once fetched.
"""
from __future__ import annotations

import asyncio
import email
import imaplib
import logging
import re
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parsedate_to_datetime

from ..config import get_settings
from ..utils.text import html_to_text
from .resend_client import InboundEmail

log = logging.getLogger("services.imap")

IMAP_TIMEOUT = 30


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def _part_text(part: Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        return ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def _bodies(msg: Message) -> tuple[str, str]:
    """Return `(text, html)` preferring text/plain; non-attachment parts only."""
    text, html = "", ""
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.is_multipart():
            continue
        disposition = str(part.get("Content-Disposition") or "")
        if "attachment" in disposition.lower():
            continue
        ctype = part.get_content_type()
        if ctype == "text/plain" and not text:
            text = _part_text(part)
        elif ctype == "text/html" and not html:
            html = _part_text(part)
    if not text and html:
        text = html_to_text(html)
    return text, html


def parse_message(raw: bytes) -> InboundEmail:
    """Parse one RFC 822 message into an `InboundEmail`."""
    msg = email.message_from_bytes(raw)
    from_pairs = getaddresses([_decode(msg.get("From"))])
    from_name, from_email = (from_pairs[0] if from_pairs else ("", ""))
    to_addrs = [addr.lower() for _, addr in getaddresses([_decode(msg.get("To") or "")]) if addr]
    text, html = _bodies(msg)
    received_at: datetime | None = None
    if msg.get("Date"):
        try:
            received_at = parsedate_to_datetime(msg["Date"])
            if received_at.tzinfo is None:
                received_at = received_at.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            received_at = None
    references = [r for r in re.split(r"\s+", (msg.get("References") or "").strip()) if r]
    return InboundEmail(
        message_id=(msg.get("Message-ID") or "").strip(),
        from_email=from_email.lower(),
        from_name=from_name or None,
        to=to_addrs,
        subject=_decode(msg.get("Subject")),
        text=text,
        html=html,
        in_reply_to=(msg.get("In-Reply-To") or "").strip() or None,
        references=references,
        received_at=received_at or datetime.now(timezone.utc),
        raw={"headers": {k: _decode(v) for k, v in msg.items()}},
    )


def _fetch_blocking(folder: str, limit: int) -> list[InboundEmail]:
    s = get_settings()
    out: list[InboundEmail] = []
    conn = imaplib.IMAP4_SSL(s.imap_host, s.imap_port, timeout=IMAP_TIMEOUT)
    try:
        conn.login(s.imap_user, s.imap_password)
        status, _ = conn.select(folder)
        if status != "OK":
            log.warning("imap select %s failed: %s", folder, status)
            return out
        status, data = conn.search(None, "UNSEEN")
        if status != "OK" or not data or not data[0]:
            return out
        ids = data[0].split()[-limit:] if limit else data[0].split()
        for num in ids:
            status, parts = conn.fetch(num, "(RFC822)")
            if status != "OK" or not parts:
                continue
            raw = next((p[1] for p in parts if isinstance(p, tuple) and len(p) > 1), None)
            if not raw:
                continue
            try:
                out.append(parse_message(raw))
            except Exception as exc:  # one bad message must not stop the batch
                log.warning("imap parse failed for %s: %s", num, exc)
                continue
            if not s.dry_run:
                conn.store(num, "+FLAGS", "\\Seen")
    finally:
        try:
            conn.logout()
        except Exception:
            pass
    return out


async def fetch_unseen(folder: str = "INBOX", limit: int = 50) -> list[InboundEmail]:
    """Fetch up to `limit` unseen messages from `folder` and mark them seen. `[]` when IMAP is not configured."""
    s = get_settings()
    if not s.imap_host:
        log.debug("imap not configured; skipping fetch")
        return []
    try:
        msgs = await asyncio.to_thread(_fetch_blocking, folder, limit)
    except (imaplib.IMAP4.error, OSError) as exc:
        log.error("imap fetch failed: %s", exc)
        return []
    log.info("imap fetched %d unseen message(s) from %s", len(msgs), folder)
    return msgs
