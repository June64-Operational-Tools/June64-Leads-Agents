"""Apollo.io people search → one RawLead per organisation with its decision-maker contacts."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.sources.base import RawContact, RawLead
from app.utils.text import normalize_domain

logger = logging.getLogger("sources.apollo")

BASE_URL = "https://api.apollo.io/api/v1"
SEARCH_URL = f"{BASE_URL}/mixed_people/api_search"  # /mixed_people/search is deprecated for API callers (422)
MATCH_URL = f"{BASE_URL}/people/match"
PER_PAGE = 25
MAX_PAGES = 10
DEFAULT_SENIORITIES = ["owner", "founder", "c_suite", "director"]
DEFAULT_EMPLOYEE_RANGES = ["1,10", "11,50", "51,200"]
LOCKED_EMAIL_MARKER = "email_not_unlocked"
DECISION_MAKER_STRENGTH = 40
RECENT_FUNDING_BONUS = 30
RECENT_FUNDING_DAYS = 180

COUNTRY_NAME_TO_ISO2: dict[str, str] = {
    "united states": "US", "usa": "US", "united states of america": "US",
    "united kingdom": "GB", "uk": "GB", "great britain": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
    "canada": "CA", "australia": "AU", "new zealand": "NZ", "ireland": "IE",
    "germany": "DE", "netherlands": "NL", "the netherlands": "NL", "sweden": "SE", "denmark": "DK", "norway": "NO",
    "finland": "FI", "switzerland": "CH", "austria": "AT", "belgium": "BE", "luxembourg": "LU",
    "france": "FR", "spain": "ES", "italy": "IT", "portugal": "PT",
    "united arab emirates": "AE", "uae": "AE", "singapore": "SG", "israel": "IL", "japan": "JP",
    "south korea": "KR", "korea": "KR", "korea, republic of": "KR", "hong kong": "HK", "qatar": "QA", "saudi arabia": "SA",
}


def country_to_iso2(name: str | None) -> str | None:
    """Map a country name as Apollo returns it to ISO2; already-ISO2 values pass through upper-cased."""
    if not name:
        return None
    key = name.strip().lower()
    if len(key) == 2 and key.isalpha():
        return key.upper()
    return COUNTRY_NAME_TO_ISO2.get(key)


def _parse_date(value: Any) -> date | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None


def _funding_recent(org: dict[str, Any]) -> bool:
    cutoff = datetime.now(timezone.utc).date() - timedelta(days=RECENT_FUNDING_DAYS)
    candidates = [org.get("latest_funding_round_date")]
    candidates.extend(ev.get("date") for ev in (org.get("funding_events") or []) if isinstance(ev, dict))
    return any((d := _parse_date(c)) is not None and d >= cutoff for c in candidates)


def person_to_contact(person: dict[str, Any], email_source: str = "apollo") -> RawContact:
    """Convert an Apollo person record to a RawContact, dropping locked placeholder emails."""
    email = person.get("email")
    if email and LOCKED_EMAIL_MARKER in email:
        email = None
    first, last = person.get("first_name"), person.get("last_name")
    return RawContact(
        full_name=person.get("name") or " ".join(x for x in (first, last) if x) or None,
        first_name=first,
        last_name=last,
        title=person.get("title"),
        email=email,
        linkedin_url=person.get("linkedin_url"),
        phone=None,
        is_decision_maker=True,
        email_source=email_source if email else None,
    )


class ApolloSource:
    """Decision-makers at small companies from Apollo's people search, grouped into organisation leads."""

    name = "apollo"

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = client

    def available(self) -> bool:
        return bool(self._settings.apollo_api_key)

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self._settings.apollo_api_key, "Content-Type": "application/json", "Cache-Control": "no-cache"}

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Search {"titles": [...], "keywords": [...], "locations": [...], "employee_ranges": [...]}.

        People are grouped by organisation; each RawLead carries one RawContact per matching person.
        """
        if not self.available():
            logger.info("apollo skipped: no API key")
            return []
        locations = query.get("locations") or [x for x in (city, country) if x]
        body: dict[str, Any] = {
            "person_titles": query.get("titles") or [],
            "person_seniorities": query.get("seniorities") or DEFAULT_SENIORITIES,
            "organization_locations": locations,
            "q_organization_keyword_tags": query.get("keywords") or [],
            "organization_num_employees_ranges": query.get("employee_ranges") or DEFAULT_EMPLOYEE_RANGES,
            "per_page": PER_PAGE,
        }

        leads_by_org: dict[str, RawLead] = {}
        client = self._client or make_client()
        try:
            for page in range(1, MAX_PAGES + 1):
                try:
                    resp = await request(client, "POST", SEARCH_URL, json=dict(body, page=page), headers=self._headers())
                except httpx.HTTPError as exc:
                    logger.warning("apollo search failed on page %d: %s", page, exc)
                    break
                people = resp.json().get("people") or []
                if not people:
                    break
                for person in people:
                    try:
                        self._merge_person(person, leads_by_org, country)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("apollo: skipping malformed person: %s", exc)
                if len(leads_by_org) >= limit or len(people) < PER_PAGE:
                    break
        finally:
            if self._client is None:
                await client.aclose()
        # Apollo's free tier obfuscates everything: no domain, no email, no surname, only has_email flags.
        # Such a lead can never be contacted, so drop it here instead of letting it clog the pipeline.
        usable = [l for l in leads_by_org.values() if l.domain or any(c.email for c in l.contacts)]
        dropped = len(leads_by_org) - len(usable)
        if dropped:
            logger.info("apollo: dropped %d organisations with no domain and no email (plan does not reveal them)", dropped)
        leads = usable[:limit]
        logger.info("apollo: %d usable organisations from titles=%s", len(leads), body["person_titles"])
        return leads

    def _merge_person(self, person: dict[str, Any], leads_by_org: dict[str, RawLead], fallback_country: str) -> None:
        org = person.get("organization") or {}
        org_name = org.get("name")
        if not org_name:
            return
        key = org.get("id") or org.get("primary_domain") or org_name.lower()
        contact = person_to_contact(person)
        if key in leads_by_org:
            leads_by_org[key].contacts.append(contact)
            return

        domain = normalize_domain(org.get("primary_domain") or org.get("website_url"))
        signal = f"Decision-maker found: {contact.title or 'owner'}"
        strength = DECISION_MAKER_STRENGTH
        if _funding_recent(org):
            stage = org.get("latest_funding_stage")
            signal += f"; Raised funding recently ({stage})" if stage else "; Raised funding recently"
            strength += RECENT_FUNDING_BONUS
        leads_by_org[key] = RawLead(
            name=org_name,
            country=country_to_iso2(org.get("country")) or (fallback_country or "").upper(),
            source=self.name,
            website=org.get("website_url") if domain else None,
            domain=domain,
            city=org.get("city"),
            region=org.get("state"),
            industry=org.get("industry"),
            employee_count=org.get("estimated_num_employees"),
            founded_year=org.get("founded_year"),
            description=org.get("short_description"),
            source_ref=org.get("id"),
            signal=signal,
            signal_strength=min(strength, 100),
            raw={"latest_funding_stage": org.get("latest_funding_stage"),
                 "latest_funding_round_date": org.get("latest_funding_round_date"),
                 "linkedin_url": org.get("linkedin_url"), "org_country": org.get("country")},
            contacts=[contact],
        )

    async def enrich_person(self, first_name: str | None, last_name: str | None, domain: str) -> RawContact | None:
        """Look up one person at ``domain`` via /people/match (work email only, no personal emails revealed)."""
        if not self.available() or not domain or not (first_name or last_name):
            return None
        body = {"first_name": first_name, "last_name": last_name, "domain": domain, "reveal_personal_emails": False}
        client = self._client or make_client()
        try:
            resp = await request(client, "POST", MATCH_URL, json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            logger.warning("apollo people/match failed for %s %s @ %s: %s", first_name, last_name, domain, exc)
            return None
        finally:
            if self._client is None:
                await client.aclose()
        person = resp.json().get("person")
        if not person:
            return None
        try:
            return person_to_contact(person)
        except Exception as exc:  # noqa: BLE001
            logger.warning("apollo: malformed person/match payload: %s", exc)
            return None


async def enrich_person(first_name: str | None, last_name: str | None, domain: str) -> RawContact | None:
    """Module-level convenience wrapper around ApolloSource.enrich_person using default settings."""
    return await ApolloSource().enrich_person(first_name, last_name, domain)
