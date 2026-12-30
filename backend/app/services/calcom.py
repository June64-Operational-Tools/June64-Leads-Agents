"""Cal.com API v2 client: availability lookup, prefilled booking links, webhook parsing/verification."""
from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode, urlparse

from ..config import get_settings
from . import _http

log = logging.getLogger("services.calcom")

API_BASE = "https://api.cal.com/v2"
SLOTS_API_VERSION = "2024-08-13"
EVENT_TYPES_API_VERSION = "2024-06-14"


@dataclass
class Booking:
    uid: str
    booking_id: int | None
    title: str
    start: datetime | None
    end: datetime | None
    timezone: str | None
    attendee_name: str | None
    attendee_email: str | None
    join_url: str | None
    status: str | None
    responses: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


def _headers(version: str | None = None) -> dict[str, str]:
    h = {"Authorization": f"Bearer {get_settings().calcom_api_key}"}
    if version:
        h["cal-api-version"] = version
    return h


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def booking_url_parts() -> tuple[str | None, str | None]:
    """`https://cal.com/{username}/{slug}` -> `(username, slug)`; team links (`/team/x/slug`) -> `("team/x", slug)`."""
    url = get_settings().calcom_booking_url
    if not url:
        return None, None
    segments = [p for p in urlparse(url).path.split("/") if p]
    if len(segments) >= 3 and segments[0] == "team":
        return "/".join(segments[:2]), segments[2]
    if len(segments) >= 2:
        return segments[0], segments[1]
    return (segments[0] if segments else None), None


async def _resolve_event_type_id() -> int | None:
    username, slug = booking_url_parts()
    if not (username and slug):
        return None
    try:
        resp = await _http.request("GET", f"{API_BASE}/event-types", headers=_headers(EVENT_TYPES_API_VERSION),
                                   params={"username": username.split("/")[-1], "eventSlug": slug})
        if resp.status_code >= 400:
            return None
        data = resp.json().get("data")
        items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
        # nested shape {"eventTypeGroups":[{"eventTypes":[...]}]} on older versions
        if items and isinstance(items[0], dict) and "eventTypeGroups" in items[0]:
            items = [et for g in items[0]["eventTypeGroups"] for et in g.get("eventTypes", [])]
        for et in items:
            if isinstance(et, dict) and et.get("slug") == slug and et.get("id") is not None:
                return int(et["id"])
        if len(items) == 1 and isinstance(items[0], dict) and items[0].get("id") is not None:
            return int(items[0]["id"])
    except Exception as exc:
        log.warning("calcom event-type resolution failed: %s", exc)
    return None


async def available_slots(start: datetime, end: datetime, timezone: str, event_type_id: int | None = None) -> list[datetime]:
    """Return available slot start times between `start` and `end`; `[]` on any failure.

    Uses `eventTypeId` when given, else `eventTypeSlug` + `username` parsed from the booking URL
    (resolving the id via /event-types first).
    """
    s = get_settings()
    if not s.calcom_api_key:
        log.info("calcom api key missing; no slots")
        return []
    params: dict[str, Any] = {
        "startTime": start.isoformat(),
        "endTime": end.isoformat(),
        "timeZone": timezone,
    }
    if event_type_id is None:
        event_type_id = await _resolve_event_type_id()
    if event_type_id is not None:
        params["eventTypeId"] = event_type_id
    else:
        username, slug = booking_url_parts()
        if not (username and slug):
            return []
        params["eventTypeSlug"] = slug
        params["username"] = username.split("/")[-1]

    try:
        resp = await _http.request("GET", f"{API_BASE}/slots/available", headers=_headers(SLOTS_API_VERSION), params=params)
        if resp.status_code >= 400:
            log.warning("calcom slots HTTP %s: %s", resp.status_code, resp.text[:200])
            return []
        data = resp.json().get("data") or {}
        slots_map = data.get("slots") if isinstance(data, dict) and "slots" in data else data
        out: list[datetime] = []
        if isinstance(slots_map, dict):
            for _day, items in slots_map.items():
                for item in items or []:
                    value = item.get("time") or item.get("start") if isinstance(item, dict) else item
                    dt = _parse_dt(value)
                    if dt:
                        out.append(dt)
        return sorted(out)
    except Exception as exc:
        log.warning("calcom slots lookup failed: %s", exc)
        return []


def booking_link(prefill: dict | None = None) -> str:
    """Booking URL with optional `name`, `email`, `notes` prefilled as query params."""
    base = get_settings().calcom_booking_url
    if not prefill:
        return base
    params = {k: str(v) for k, v in prefill.items() if k in ("name", "email", "notes") and v}
    if not params:
        return base
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}{urlencode(params)}"


def parse_webhook(payload: dict) -> tuple[str, Booking | None]:
    """Parse a Cal.com webhook body into `(trigger_event, Booking)`.

    Handles BOOKING_CREATED / BOOKING_RESCHEDULED / BOOKING_CANCELLED / MEETING_ENDED; other triggers
    return `(trigger, None)`.
    """
    trigger = str(payload.get("triggerEvent") or "")
    body = payload.get("payload") or {}
    if trigger not in {"BOOKING_CREATED", "BOOKING_RESCHEDULED", "BOOKING_CANCELLED", "MEETING_ENDED"} or not isinstance(body, dict):
        return trigger, None
    attendees = body.get("attendees") or []
    attendee = attendees[0] if attendees and isinstance(attendees[0], dict) else {}
    metadata = body.get("metadata") or {}
    join_url = metadata.get("videoCallUrl") if isinstance(metadata, dict) else None
    location = body.get("location")
    if not join_url and isinstance(location, str) and location.startswith("http"):
        join_url = location
    responses = body.get("responses") or {}
    booking_id = body.get("bookingId") or body.get("id")
    try:
        booking_id = int(booking_id) if booking_id is not None else None
    except (TypeError, ValueError):
        booking_id = None
    organizer = body.get("organizer") if isinstance(body.get("organizer"), dict) else {}
    tz = attendee.get("timeZone") or organizer.get("timeZone")
    booking = Booking(
        uid=str(body.get("uid") or ""),
        booking_id=booking_id,
        title=str(body.get("title") or ""),
        start=_parse_dt(body.get("startTime")),
        end=_parse_dt(body.get("endTime")),
        timezone=tz,
        attendee_name=attendee.get("name"),
        attendee_email=(attendee.get("email") or "").lower() or None,
        join_url=join_url,
        status=str(body.get("status") or "").lower() or None,
        responses=responses if isinstance(responses, dict) else {},
        raw=body,
    )
    return trigger, booking


def verify_webhook(payload: bytes, signature_header: str | None, secret: str) -> bool:
    """Verify `x-cal-signature-256` = HMAC-SHA256 hex digest of the raw body with the webhook secret."""
    if not secret or not signature_header:
        return False
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature_header.strip().lower(), expected)
