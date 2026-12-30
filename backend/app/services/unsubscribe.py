"""Signed one-click unsubscribe tokens: `urlsafe_b64(email) + "." + HMAC-SHA256(email)[:24]`."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging

log = logging.getLogger("services.unsubscribe")

SIG_LEN = 24


def _sig(email: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), email.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")[:SIG_LEN]


def make_token(email: str, secret: str) -> str:
    """Build an unsubscribe token for `email` (normalised to lower-case)."""
    norm = email.strip().lower()
    payload = base64.urlsafe_b64encode(norm.encode("utf-8")).decode().rstrip("=")
    return f"{payload}.{_sig(norm, secret)}"


def parse_token(token: str, secret: str) -> str | None:
    """Return the email encoded in `token` if its signature is valid, else None."""
    if not token or "." not in token:
        return None
    payload, _, sig = token.rpartition(".")
    try:
        padded = payload + "=" * (-len(payload) % 4)
        email = base64.urlsafe_b64decode(padded.encode()).decode("utf-8")
    except Exception:
        return None
    if "@" not in email:
        return None
    if not hmac.compare_digest(sig, _sig(email, secret)):
        log.info("unsubscribe token signature mismatch")
        return None
    return email
