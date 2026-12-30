"""Resend email API client: outbound sending, Svix webhook verification, inbound parsing.

All outbound side effects respect `Settings.dry_run` (nothing leaves the box, a fake `dry_*` id is returned).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from ..config import get_settings
from ..utils.text import html_to_text
from . import _http

log = logging.getLogger("services.resend")

API_BASE = "https://api.resend.com"
UNSUBSCRIBE_TOKEN_HEADER = "X-Unsubscribe-Token"  # pseudo-header: consumed here, never sent to Resend
SVIX_TOLERANCE_SECONDS = 5 * 60
_TAG_RE = re.compile(r"[^A-Za-z0-9_-]+")


class EmailSendError(Exception):
    """Raised when the provider rejects the message (4xx other than 429) or is unavailable."""


@dataclass
class SendResult:
    id: str
    provider: str
    status: str


@dataclass
class InboundEmail:
    message_id: str
    from_email: str
    from_name: str | None
    to: list[str]
    subject: str
    text: str
    html: str
    in_reply_to: str | None
    references: list[str] = field(default_factory=list)
    received_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------------------
# Outbound
# --------------------------------------------------------------------------------------

def _default_from() -> tuple[str, str]:
    s = get_settings()
    email = s.resend_from_email or (f"hello@{s.resend_from_domain}" if s.resend_from_domain else "hello@june64.uk")
    return email, s.resend_from_name


def _clean_tag(value: str) -> str:
    return _TAG_RE.sub("_", str(value))[:256] or "none"


def build_list_unsubscribe(reply_to: str, token: str | None) -> str:
    """`List-Unsubscribe` header value: mailto part plus the one-click URL when a token is known."""
    parts = [f"<mailto:{reply_to}?subject=unsubscribe>"]
    if token:
        parts.append(f"<{get_settings().public_base_url.rstrip('/')}/u/{token}>")
    return ", ".join(parts)


async def send_email(
    *,
    to: str,
    subject: str,
    html: str,
    text: str,
    from_email: str | None = None,
    from_name: str | None = None,
    reply_to: str | None = None,
    headers: dict[str, str] | None = None,
    tags: dict[str, str] | None = None,
    in_reply_to: str | None = None,
    references: list[str] | None = None,
) -> SendResult:
    """Send one email through Resend.

    `headers` may carry the pseudo-header `X-Unsubscribe-Token`; it is removed and used to build the
    one-click `List-Unsubscribe` URL. Raises `EmailSendError` on 4xx (429 is retried, then raised as well).
    """
    s = get_settings()
    default_email, default_name = _default_from()
    from_email = from_email or default_email
    from_name = from_name or default_name
    reply_to = reply_to or s.resend_reply_to or from_email

    hdrs = dict(headers or {})
    token = hdrs.pop(UNSUBSCRIBE_TOKEN_HEADER, None)
    hdrs["List-Unsubscribe"] = build_list_unsubscribe(reply_to, token)
    if token:
        hdrs["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    if in_reply_to:
        hdrs["In-Reply-To"] = in_reply_to
    if references:
        hdrs["References"] = " ".join(references)

    payload: dict[str, Any] = {
        "from": f"{from_name} <{from_email}>",
        "to": [to],
        "subject": subject,
        "html": html,
        "text": text,
        "reply_to": reply_to,
        "headers": hdrs,
    }
    if tags:
        payload["tags"] = [{"name": _clean_tag(k), "value": _clean_tag(v)} for k, v in tags.items()]

    if s.dry_run:
        fake_id = f"dry_{uuid.uuid4().hex[:16]}"
        log.info("[dry_run] would send email to=%s subject=%r from=%s tags=%s id=%s", to, subject, payload["from"], tags, fake_id)
        return SendResult(id=fake_id, provider="resend", status="dry_run")

    if not s.resend_api_key:
        raise EmailSendError("RESEND_API_KEY not configured")

    try:
        resp = await _http.request(
            "POST",
            f"{API_BASE}/emails",
            headers={"Authorization": f"Bearer {s.resend_api_key}", "Content-Type": "application/json"},
            json=payload,
        )
    except _http.RetryableHTTPError as exc:  # exhausted retries on 429/5xx
        raise EmailSendError(f"Resend unavailable: HTTP {exc.response.status_code} {exc.response.text[:300]}") from exc
    except Exception as exc:  # network
        raise EmailSendError(f"Resend network error: {exc}") from exc

    if resp.status_code >= 400:
        log.error("resend rejected message to=%s status=%s body=%s", to, resp.status_code, resp.text[:500])
        raise EmailSendError(f"Resend HTTP {resp.status_code}: {resp.text[:300]}")

    data = resp.json() if resp.content else {}
    msg_id = str(data.get("id") or "")
    log.info("email sent to=%s subject=%r id=%s", to, subject, msg_id)
    return SendResult(id=msg_id, provider="resend", status="queued")


# --------------------------------------------------------------------------------------
# Webhooks (Svix signatures)
# --------------------------------------------------------------------------------------

def _header(headers: dict, name: str) -> str | None:
    lower = {str(k).lower(): v for k, v in headers.items()}
    return lower.get(name.lower())


def verify_webhook(payload: bytes, headers: dict, secret: str) -> bool:
    """Verify a Resend (Svix) webhook signature.

    Expects headers `svix-id`, `svix-timestamp`, `svix-signature` (case-insensitive). `secret` is the
    `whsec_...` string; the part after the prefix is base64. Signatures older than 5 minutes are rejected.
    """
    if not secret:
        return False
    msg_id = _header(headers, "svix-id")
    ts = _header(headers, "svix-timestamp")
    sig_header = _header(headers, "svix-signature")
    if not (msg_id and ts and sig_header):
        return False
    try:
        ts_int = int(ts)
    except ValueError:
        return False
    if abs(time.time() - ts_int) > SVIX_TOLERANCE_SECONDS:
        log.warning("svix webhook rejected: timestamp %s outside tolerance", ts)
        return False

    raw_secret = secret.split("whsec_", 1)[1] if secret.startswith("whsec_") else secret
    try:
        key = base64.b64decode(raw_secret)
    except Exception:
        return False
    body = payload.decode("utf-8") if isinstance(payload, (bytes, bytearray)) else str(payload)
    to_sign = f"{msg_id}.{ts}.{body}".encode()
    expected = base64.b64encode(hmac.new(key, to_sign, hashlib.sha256).digest()).decode()

    for candidate in sig_header.split():
        version, _, sig = candidate.partition(",")
        if version != "v1" or not sig:
            continue
        if hmac.compare_digest(sig, expected):
            return True
    return False


def parse_resend_event(payload: dict) -> tuple[str, dict]:
    """Return `(event_type, data)` from a Resend webhook body, e.g. `("email.delivered", {...})`."""
    event_type = str(payload.get("type") or "")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        data = {}
    return event_type, data


# --------------------------------------------------------------------------------------
# Inbound
# --------------------------------------------------------------------------------------

_ADDR_RE = re.compile(r"^\s*(?:\"?([^\"<]*?)\"?\s*)?<\s*([^<>\s]+@[^<>\s]+)\s*>\s*$")


def _split_address(value: Any) -> tuple[str, str | None]:
    """`'Jane Doe <jane@x.com>'` -> `('jane@x.com', 'Jane Doe')`; bare address -> `(addr, None)`."""
    if isinstance(value, dict):
        return str(value.get("email") or value.get("address") or ""), value.get("name") or None
    if isinstance(value, list):
        value = value[0] if value else ""
    v = str(value or "").strip()
    m = _ADDR_RE.match(v)
    if m:
        return m.group(2).lower(), (m.group(1) or "").strip() or None
    return v.lower(), None


def _as_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [p.strip() for p in re.split(r"[,\s]+", value) if p.strip()]
    return [str(v) for v in value]


def _headers_map(raw_headers: Any) -> dict[str, str]:
    if isinstance(raw_headers, dict):
        return {str(k).lower(): str(v) for k, v in raw_headers.items()}
    out: dict[str, str] = {}
    if isinstance(raw_headers, list):
        for h in raw_headers:
            if isinstance(h, dict) and h.get("name"):
                out[str(h["name"]).lower()] = str(h.get("value", ""))
    return out


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def inbound_from_payload(data: dict) -> InboundEmail:
    """Build an `InboundEmail` from an `email.received` webhook `data` (or a fetched email object)."""
    hdrs = _headers_map(data.get("headers"))
    from_email, from_name = _split_address(data.get("from"))
    text = data.get("text") or ""
    html = data.get("html") or ""
    if not text and html:
        text = html_to_text(html)
    message_id = (data.get("message_id") or hdrs.get("message-id") or data.get("email_id") or data.get("id") or "").strip()
    in_reply_to = (data.get("in_reply_to") or hdrs.get("in-reply-to") or "").strip() or None
    references = _as_list(data.get("references") or hdrs.get("references"))
    return InboundEmail(
        message_id=message_id,
        from_email=from_email,
        from_name=from_name,
        to=[_split_address(t)[0] for t in _as_list(data.get("to"))],
        subject=str(data.get("subject") or ""),
        text=text,
        html=html,
        in_reply_to=in_reply_to,
        references=references,
        received_at=_parse_dt(data.get("created_at") or data.get("received_at")) or datetime.now(timezone.utc),
        raw=data,
    )


async def fetch_inbound(email_id: str) -> InboundEmail:
    """Fetch a received email's full body by id (GET /emails/receiving/{id}, falling back to /emails/{id})."""
    s = get_settings()
    if s.dry_run or not s.resend_api_key:
        log.info("[dry_run] would fetch inbound email %s", email_id)
        return inbound_from_payload({"id": email_id, "from": "dry@example.com", "subject": "", "text": ""})

    headers = {"Authorization": f"Bearer {s.resend_api_key}"}
    resp = await _http.request("GET", f"{API_BASE}/emails/receiving/{email_id}", headers=headers)
    if resp.status_code == 404:
        resp = await _http.request("GET", f"{API_BASE}/emails/{email_id}", headers=headers)
    if resp.status_code >= 400:
        raise EmailSendError(f"Resend fetch failed HTTP {resp.status_code}: {resp.text[:300]}")
    return inbound_from_payload(resp.json())


# --------------------------------------------------------------------------------------
# Reply cleaning
# --------------------------------------------------------------------------------------

# A quote header may wrap onto a second line ("On Mon, 1 Jan 2026 at 10:00, Jane Doe\n<jane@x.com> wrote:").
_QUOTE_HEADER_RES = [
    re.compile(r"^On\b[^\n]{0,300}(?:\n[^\n]{0,200})?\bwrote:\s*$", re.M),                 # English
    re.compile(r"^Am\b[^\n]{0,300}(?:\n[^\n]{0,200})?\bschrieb\b[^\n]{0,100}:\s*$", re.M),  # German
    re.compile(r"^Le\b[^\n]{0,300}(?:\n[^\n]{0,200})?\ba\s+écrit\s*:\s*$", re.M),           # French
    re.compile(r"^El\b[^\n]{0,300}(?:\n[^\n]{0,200})?\bescribió\s*:\s*$", re.M),            # Spanish
    re.compile(r"^Il\b[^\n]{0,300}(?:\n[^\n]{0,200})?\bha\s+scritto\s*:\s*$", re.M),        # Italian
    re.compile(r"^Op\b[^\n]{0,300}(?:\n[^\n]{0,200})?\bschreef\b[^\n]{0,100}:\s*$", re.M),  # Dutch
    re.compile(r"^-{2,}\s*(?:Original Message|Ursprüngliche Nachricht|Message d'origine|Mensaje original|Messaggio originale|Oorspronkelijk bericht)\s*-{2,}\s*$", re.M | re.I),
    re.compile(r"^(?:\*?From|Von|De|Da|Van)\*?:\s[^\n]+\n(?:[^\n]*\n){0,3}?\*?(?:Sent|Gesendet|Envoyé|Enviado|Inviato|Verzonden|Date|Datum)\*?:", re.M),
    re.compile(r"^>", re.M),
    re.compile(r"^-- \s*$", re.M),  # signature delimiter
    re.compile(r"^_{5,}\s*$", re.M),  # Outlook separator
]


def strip_quoted_reply(text: str) -> str:
    """Return only the fresh part of a reply: drop quoted history, forwarded headers and signatures."""
    if not text:
        return ""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    cut = len(normalized)
    for rx in _QUOTE_HEADER_RES:
        m = rx.search(normalized)
        if m and m.start() < cut:
            cut = m.start()
    fresh = normalized[:cut]
    # trailing blank lines / stray separators
    fresh = re.sub(r"\n{3,}", "\n\n", fresh).strip()
    return fresh
