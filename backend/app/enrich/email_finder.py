"""Decision-maker email discovery: Hunter → Prospeo → Snov.io → scraped site emails, with early stop."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from typing import Awaitable, Callable

import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.utils.text import is_role_address, split_name

logger = logging.getLogger("enrich.email_finder")

HUNTER_DOMAIN_SEARCH_URL = "https://api.hunter.io/v2/domain-search"
PROSPEO_SEARCH_URL = "https://api.prospeo.io/search-person"
PROSPEO_ENRICH_URL = "https://api.prospeo.io/enrich-person"
PROSPEO_MAX_REVEALS = 2  # each reveal costs a credit (free plan: 75/month), so only unmask the best candidates
PROSPEO_MIN_INTERVAL = 1.2  # seconds between Prospeo calls; the API rate-limits account-wide, not per connection
_prospeo_gate = asyncio.Lock()
_prospeo_last = 0.0


async def _prospeo_call(client: httpx.AsyncClient, url: str, payload: dict, api_key: str) -> dict | None:
    """One throttled Prospeo call. Returns the JSON body, or None when Prospeo has nothing / is rate-limiting."""
    global _prospeo_last
    async with _prospeo_gate:
        wait = PROSPEO_MIN_INTERVAL - (time.monotonic() - _prospeo_last)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            resp = await client.post(url, json=payload, headers={"X-KEY": api_key, "Content-Type": "application/json"}, timeout=30)
        finally:
            _prospeo_last = time.monotonic()
    if resp.status_code >= 400:
        code = ""
        try:
            code = str(resp.json().get("error_code") or "")
        except ValueError:
            code = resp.text[:80]
        # NO_RESULTS / NO_MATCH are ordinary outcomes for small businesses, not failures
        logger.debug("prospeo %s -> %s %s", url.rsplit("/", 1)[-1], resp.status_code, code)
        return None
    body = resp.json()
    return None if body.get("error") else body
SNOV_TOKEN_URL = "https://api.snov.io/v1/oauth/access_token"
SNOV_DOMAIN_EMAILS_URL = "https://api.snov.io/v2/domain-emails-with-info"
PROVIDER_LIMIT = 10
ROLE_EMAIL_CONFIDENCE = 40
SCRAPED_PERSONAL_CONFIDENCE = 55
DECISION_MAKER_BONUS = 20
HIGH_CONFIDENCE = 80

DECISION_TITLE_RE = re.compile(
    r"owner|founder|ceo|director|principal|managing|partner|practice manager|inhaber|geschäftsführer|gérant|directeur|"
    r"titular|proprietario",
    re.IGNORECASE,
)


@dataclass
class FoundContact:
    email: str
    first_name: str | None = None
    last_name: str | None = None
    full_name: str | None = None
    title: str | None = None
    linkedin_url: str | None = None
    confidence: int = 0
    source: str = ""
    is_role: bool = False


def is_decision_maker_title(title: str | None) -> bool:
    """True when a job title looks like an owner / founder / director level role (multi-language)."""
    return bool(title and DECISION_TITLE_RE.search(title))


def _finalise(contact: FoundContact) -> FoundContact:
    if is_decision_maker_title(contact.title):
        contact.confidence = min(contact.confidence + DECISION_MAKER_BONUS, 100)
    contact.email = contact.email.lower()
    if not contact.full_name and (contact.first_name or contact.last_name):
        contact.full_name = " ".join(x for x in (contact.first_name, contact.last_name) if x)
    return contact


def _is_good_enough(contacts: list[FoundContact]) -> bool:
    return any(c.confidence >= HIGH_CONFIDENCE and not c.is_role and is_decision_maker_title(c.title) for c in contacts)


async def _hunter(client: httpx.AsyncClient, settings: Settings, domain: str) -> list[FoundContact]:
    if not settings.hunter_api_key:
        return []
    params = {"domain": domain, "api_key": settings.hunter_api_key, "limit": PROVIDER_LIMIT, "seniority": "executive,senior"}
    resp = await request(client, "GET", HUNTER_DOMAIN_SEARCH_URL, params=params)
    out: list[FoundContact] = []
    for e in (resp.json().get("data") or {}).get("emails") or []:
        email = e.get("value")
        if not email:
            continue
        out.append(_finalise(FoundContact(
            email=email, first_name=e.get("first_name"), last_name=e.get("last_name"), title=e.get("position"),
            linkedin_url=e.get("linkedin"), confidence=int(e.get("confidence") or 0), source="hunter",
            is_role=e.get("type") == "generic" or is_role_address(email),
        )))
    return out


async def _prospeo(client: httpx.AsyncClient, settings: Settings, domain: str) -> list[FoundContact]:
    """Two calls: search-person returns masked emails + person_id, enrich-person unmasks one (costs a credit).

    Only decision-maker-looking people are unmasked, at most PROSPEO_MAX_REVEALS per domain.
    """
    if not settings.prospeo_api_key:
        return []
    data = await _prospeo_call(client, PROSPEO_SEARCH_URL,
                               {"page": 1, "filters": {"company": {"websites": {"include": [domain]}}}}, settings.prospeo_api_key)
    if not data:
        return []
    # the search result already says whether an email exists; enriching an UNAVAILABLE person just returns NO_MATCH
    people = [r for r in (data.get("results") or []) if isinstance(r, dict)
              and str((((r.get("person") or {}).get("email")) or {}).get("status", "")).upper() not in ("", "UNAVAILABLE")]
    # best first: decision-maker titles
    people.sort(key=lambda r: is_decision_maker_title((r.get("person") or {}).get("current_job_title")), reverse=True)

    out: list[FoundContact] = []
    for row in people[:PROSPEO_MAX_REVEALS]:
        person = row.get("person") or {}
        pid = person.get("person_id")
        if not pid:
            continue
        ed = await _prospeo_call(client, PROSPEO_ENRICH_URL, {"data": {"person_id": pid}, "only_verified_email": False}, settings.prospeo_api_key)
        if not ed:
            continue
        p = ed.get("person") or {}
        em = p.get("email") or {}
        email = em.get("email") if isinstance(em, dict) else em
        if not email or not em.get("revealed", True):
            continue
        out.append(_finalise(FoundContact(
            email=email, first_name=p.get("first_name"), last_name=p.get("last_name"),
            full_name=p.get("full_name"), title=p.get("current_job_title") or person.get("current_job_title"),
            linkedin_url=p.get("linkedin_url"),
            confidence=90 if str(em.get("status", "")).upper() == "VERIFIED" else 60, source="prospeo",
            is_role=is_role_address(email),
        )))
    return out


async def _snov(client: httpx.AsyncClient, settings: Settings, domain: str) -> list[FoundContact]:
    if not (settings.snov_client_id and settings.snov_client_secret):
        return []
    token_resp = await request(client, "POST", SNOV_TOKEN_URL, json={
        "grant_type": "client_credentials", "client_id": settings.snov_client_id, "client_secret": settings.snov_client_secret,
    })
    token = token_resp.json().get("access_token")
    if not token:
        logger.info("snov: no access token returned")
        return []
    resp = await request(client, "POST", SNOV_DOMAIN_EMAILS_URL, json={"domain": domain, "type": "personal", "limit": PROVIDER_LIMIT},
                         headers={"Authorization": f"Bearer {token}"})
    data = resp.json()
    out: list[FoundContact] = []
    for e in data.get("emails") or data.get("data") or []:
        email = e.get("email")
        if not email:
            continue
        status = str(e.get("status") or (e.get("smtp_status") or "")).lower()
        out.append(_finalise(FoundContact(
            email=email, first_name=e.get("firstName") or e.get("first_name"), last_name=e.get("lastName") or e.get("last_name"),
            title=e.get("position"), linkedin_url=e.get("linkedin") or e.get("sourcePage"),
            confidence=85 if status in ("verified", "valid") else 55, source="snov",
            is_role=e.get("type") == "generic" or is_role_address(email),
        )))
    return out


def _from_site(site_emails: list[str], domain: str) -> list[FoundContact]:
    out: list[FoundContact] = []
    for email in site_emails:
        if not email or "@" not in email:
            continue
        local, _, mail_domain = email.lower().partition("@")
        if mail_domain != domain.lower() and not mail_domain.endswith("." + domain.lower()):
            continue
        if is_role_address(email):
            out.append(FoundContact(email=email.lower(), confidence=ROLE_EMAIL_CONFIDENCE, source="scraper", is_role=True))
            continue
        first, last = None, None
        if "." in local and all(part.isalpha() for part in local.split(".")[:2]):
            first, last = (p.capitalize() for p in local.split(".")[:2])
        out.append(FoundContact(email=email.lower(), first_name=first, last_name=last,
                                full_name=" ".join(x for x in (first, last) if x) or None,
                                confidence=SCRAPED_PERSONAL_CONFIDENCE, source="scraper", is_role=False))
    return out


_Provider = Callable[[httpx.AsyncClient, Settings, str], Awaitable[list[FoundContact]]]
PROVIDERS: tuple[tuple[str, _Provider], ...] = (("hunter", _hunter), ("prospeo", _prospeo), ("snov", _snov))


async def find_contacts(
    domain: str,
    company_name: str,
    site_emails: list[str],
    country: str,
    max_results: int = 3,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> list[FoundContact]:
    """Waterfall across Hunter, Prospeo and Snov.io, stopping as soon as a high-confidence (>=80) personal
    decision-maker email is found; emails scraped from the site are always merged in (they are free), personal
    ones first, role addresses (info@ ...) at confidence 40. Results are deduplicated by email and sorted by
    confidence descending. A failing provider is logged and skipped.
    """
    settings = settings or get_settings()
    if not domain:
        return []
    found: list[FoundContact] = []
    own_client = client is None
    client = client or make_client()
    try:
        for name, provider in PROVIDERS:
            try:
                results = await provider(client, settings, domain)
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                logger.warning("%s failed for %s (%s, %s): %s", name, domain, company_name, country, exc)
                continue
            if results:
                logger.info("%s: %d emails for %s", name, len(results), domain)
            found.extend(results)
            if _is_good_enough(found):
                break
    finally:
        if own_client:
            await client.aclose()

    found.extend(_from_site(site_emails or [], domain))

    by_email: dict[str, FoundContact] = {}
    for c in found:
        existing = by_email.get(c.email)
        if existing is None or c.confidence > existing.confidence:
            by_email[c.email] = c
    ranked = sorted(by_email.values(), key=lambda c: (c.confidence, not c.is_role), reverse=True)
    return ranked[:max_results]
