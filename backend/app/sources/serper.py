"""Serper.dev sources: Google Places results and job-board search results (hiring intent)."""
from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.sources._signals import maps_signal
from app.sources.base import RawLead
from app.utils.text import normalize_domain

logger = logging.getLogger("sources.serper")

PLACES_URL = "https://google.serper.dev/places"
SEARCH_URL = "https://google.serper.dev/search"
PLACES_PAGE_SIZE = 20
MAX_PLACES_PAGES = 5
JOBS_PER_SITE = 20
HIRING_SIGNAL_STRENGTH = 70

_SITE_SUFFIX_RE = re.compile(
    r"\s*[|\-–:]\s*(LinkedIn|Indeed(?:\.com|\.co\.uk)?|Glassdoor(?:\.co\.uk)?|Reed(?:\.co\.uk)?|Seek|Totaljobs|CV-Library)\s*$",
    re.IGNORECASE,
)
_HIRING_RE = re.compile(r"^(?P<company>.+?)\s+(?:is\s+)?hiring\b", re.IGNORECASE)
_JOB_AT_RE = re.compile(r"^.+?\s+(?:job\s+|position\s+|vacancy\s+)?at\s+(?P<company>.+?)(?:\s+in\s+.+)?$", re.IGNORECASE)
_SEGMENT_SPLIT_RE = re.compile(r"\s[-–|]\s")


def _headers(key: str) -> dict[str, str]:
    return {"X-API-KEY": key, "Content-Type": "application/json"}


def extract_company(title: str, role: str | None = None, location: str | None = None) -> str | None:
    """Pull the employer name out of a job-post page title.

    Handles "Receptionist - Acme Dental | LinkedIn", "Acme Dental hiring Receptionist in Manchester | LinkedIn",
    "Receptionist job at Acme Dental in Manchester" and "Receptionist - Manchester - Acme Dental". Returns None
    when no plausible company segment remains.
    """
    cleaned = _SITE_SUFFIX_RE.sub("", (title or "").strip())
    cleaned = _SITE_SUFFIX_RE.sub("", cleaned)  # titles may carry two suffixes ("... - Indeed.com | LinkedIn")
    if not cleaned:
        return None

    m = _HIRING_RE.match(cleaned)
    if m:
        return m.group("company").strip() or None
    m = _JOB_AT_RE.match(cleaned)
    if m:
        return m.group("company").strip(" .") or None

    segments = [s.strip() for s in _SEGMENT_SPLIT_RE.split(cleaned) if s.strip()]
    if len(segments) < 2:
        return None
    role_l = (role or "").lower()
    loc_l = (location or "").lower()
    for seg in segments[1:]:
        seg_l = seg.lower()
        if role_l and role_l in seg_l and len(seg_l) <= len(role_l) + 12:
            continue
        if loc_l and loc_l in seg_l and len(seg_l) <= len(loc_l) + 12:
            continue
        if re.search(r"\b(jobs?|careers?|vacanc(y|ies)|salary|£|\$|€)\b", seg_l):
            continue
        return seg
    return None


class SerperPlacesSource:
    """Google Maps listings via Serper's /places endpoint (cheaper alternative to the Places API)."""

    name = "serper_places"

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = client

    def available(self) -> bool:
        return bool(self._settings.serper_api_key)

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Search {"text": "dentist in Manchester"} and page through Serper places results until ``limit``."""
        if not self.available():
            logger.info("serper_places skipped: no API key")
            return []
        text = query.get("text")
        if not text:
            logger.warning("serper_places: query has no 'text'")
            return []

        leads: list[RawLead] = []
        seen: set[str] = set()
        client = self._client or make_client()
        try:
            for page in range(1, MAX_PLACES_PAGES + 1):
                body = {"q": text, "gl": (country or "us").lower(), "hl": "en", "num": PLACES_PAGE_SIZE, "page": page}
                try:
                    resp = await request(client, "POST", PLACES_URL, json=body, headers=_headers(self._settings.serper_api_key))
                except httpx.HTTPError as exc:
                    logger.warning("serper_places request failed: %s", exc)
                    break
                places = resp.json().get("places") or []
                if not places:
                    break
                for item in places:
                    try:
                        lead = self._to_lead(item, country, city)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("serper_places: skipping malformed place: %s", exc)
                        continue
                    if lead is None:
                        continue
                    key = lead.source_ref or lead.name.lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    leads.append(lead)
                    if len(leads) >= limit:
                        break
                if len(leads) >= limit or len(places) < PLACES_PAGE_SIZE:
                    break
        finally:
            if self._client is None:
                await client.aclose()
        logger.info("serper_places: %d leads for %r", len(leads), text)
        return leads

    def _to_lead(self, item: dict[str, Any], country: str, city: str | None) -> RawLead | None:
        name = item.get("title")
        if not name:
            return None
        website = item.get("website")
        domain = normalize_domain(website)
        rating = item.get("rating")
        review_count = item.get("ratingCount")
        signal, strength = maps_signal(website if domain else None, rating, review_count, [], has_hours=True)
        cid = item.get("cid")
        return RawLead(
            name=name,
            country=(country or "").upper(),
            source=self.name,
            website=website if domain else None,
            domain=domain,
            city=city,
            category=item.get("category"),
            phone=item.get("phoneNumber"),
            address=item.get("address"),
            rating=float(rating) if rating is not None else None,
            review_count=int(review_count) if review_count is not None else None,
            source_ref=str(cid) if cid else None,
            signal=signal,
            signal_strength=strength,
            raw={"cid": cid, "website": website, "latitude": item.get("latitude"), "longitude": item.get("longitude")},
        )


class SerperJobsSource:
    """Companies currently hiring for a role, discovered through site-restricted Google searches of job boards."""

    name = "serper_jobs"

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = client

    def available(self) -> bool:
        return bool(self._settings.serper_api_key)

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Search {"role": "receptionist", "location": "Manchester", "sites": ["linkedin.com/jobs", "indeed.com"]}.

        One search per site; company names are extracted from result titles and deduplicated case-insensitively.
        """
        if not self.available():
            logger.info("serper_jobs skipped: no API key")
            return []
        role = query.get("role")
        if not role:
            logger.warning("serper_jobs: query has no 'role'")
            return []
        location = query.get("location") or city or ""
        sites = query.get("sites") or ["linkedin.com/jobs", "indeed.com"]

        leads: list[RawLead] = []
        seen: set[str] = set()
        client = self._client or make_client()
        try:
            for site in sites:
                if len(leads) >= limit:
                    break
                q = f'site:{site} "{role}"' + (f' "{location}"' if location else "")
                body = {"q": q, "gl": (country or "us").lower(), "hl": "en", "num": JOBS_PER_SITE}
                try:
                    resp = await request(client, "POST", SEARCH_URL, json=body, headers=_headers(self._settings.serper_api_key))
                except httpx.HTTPError as exc:
                    logger.warning("serper_jobs request failed for %s: %s", site, exc)
                    continue
                site_label = site.split("/")[0]
                for item in resp.json().get("organic") or []:
                    try:
                        lead = self._to_lead(item, role, location, site_label, country)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("serper_jobs: skipping malformed result: %s", exc)
                        continue
                    if lead is None or lead.name.lower() in seen:
                        continue
                    seen.add(lead.name.lower())
                    leads.append(lead)
                    if len(leads) >= limit:
                        break
        finally:
            if self._client is None:
                await client.aclose()
        logger.info("serper_jobs: %d companies hiring %r in %r", len(leads), role, location)
        return leads

    def _to_lead(self, item: dict[str, Any], role: str, location: str, site_label: str, country: str) -> RawLead | None:
        title = item.get("title") or ""
        company = extract_company(title, role, location)
        if not company:
            return None
        return RawLead(
            name=company,
            country=(country or "").upper(),
            source=self.name,
            city=location or None,
            source_ref=item.get("link"),
            signal=f"Hiring a {role} (job post seen on {site_label})",
            signal_strength=HIRING_SIGNAL_STRENGTH,
            raw={"title": title, "link": item.get("link"), "snippet": item.get("snippet"), "site": site_label, "role": role},
        )
