"""Poll Resend's received-mail list (GET /emails/receiving) so replies reach the SDR without a public webhook URL.

Used until the backend has a public HTTPS base URL (then the `email.received` webhook does the same job instantly).
Each received email id is fetched once; dedupe happens in `sdr.intake` via `messages.provider_message_id`.
"""
from __future__ import annotations

import logging

from ..config import get_settings
from . import _http
from .resend_client import API_BASE, InboundEmail, fetch_inbound

log = logging.getLogger("services.resend_inbound")
_seen: set[str] = set()


async def list_received(limit: int = 50) -> list[dict]:
    s = get_settings()
    if not s.resend_api_key:
        return []
    resp = await _http.request("GET", f"{API_BASE}/emails/receiving", params={"limit": limit},
                               headers={"Authorization": f"Bearer {s.resend_api_key}"})
    if resp.status_code >= 400:
        log.warning("resend receiving list failed %s: %s", resp.status_code, resp.text[:200])
        return []
    data = resp.json().get("data") or []
    return [d for d in data if isinstance(d, dict)]


async def fetch_new(already_known: set[str] | None = None, limit: int = 50) -> list[InboundEmail]:
    """Return full InboundEmail objects for received emails not yet processed in this process or in `already_known`."""
    known = set(already_known or ()) | _seen
    out: list[InboundEmail] = []
    for item in await list_received(limit):
        rid = str(item.get("id") or "")
        if not rid or rid in known:
            continue
        try:
            mail = await fetch_inbound(rid)
        except Exception as e:  # noqa: BLE001
            log.warning("fetch_inbound %s failed: %s", rid, e)
            continue
        if not mail.message_id:
            mail.message_id = rid
        mail.raw.setdefault("resend_receiving_id", rid)
        _seen.add(rid)
        out.append(mail)
    return out
