"""UK Companies House: newly incorporated companies by SIC code, plus active directors."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.sources.base import RawContact, RawLead

logger = logging.getLogger("sources.companies_house")

BASE_URL = "https://api.company-information.service.gov.uk"
ADVANCED_SEARCH_URL = f"{BASE_URL}/advanced-search/companies"
PAGE_SIZE = 100
MAX_PAGES = 20
DEFAULT_WINDOW_DAYS = 120
NEW_COMPANY_STRENGTH = 35
DIRECTOR_ROLES = {"director", "llp-member", "llp-designated-member", "corporate-director"}


def _flatten_address(addr: dict[str, Any] | None) -> str | None:
    if not addr:
        return None
    keys = ("premises", "address_line_1", "address_line_2", "locality", "region", "postal_code", "country")
    parts = [str(addr[k]).strip() for k in keys if addr.get(k)]
    return ", ".join(parts) or None


def _split_officer_name(name: str) -> tuple[str, str | None, str | None]:
    """Companies House returns 'SURNAME, Forename Middle'; return (full, first, last) in natural order."""
    if "," in name:
        last, _, rest = name.partition(",")
        last = last.strip().title()
        first = rest.strip().split()[0] if rest.strip() else None
        full = " ".join(x for x in (rest.strip(), last) if x)
        return full, first, last
    parts = name.split()
    return name, (parts[0] if parts else None), (" ".join(parts[1:]) or None)


class CompaniesHouseSource:
    """Recently incorporated active UK companies filtered by SIC code (new business = needs website/automation)."""

    name = "companies_house"
    country = "GB"

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = client

    def available(self) -> bool:
        return bool(self._settings.companies_house_api_key)

    def _auth(self) -> tuple[str, str]:
        return (self._settings.companies_house_api_key, "")

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Search {"sic_codes": ["86230"], "incorporated_within_days": 120, "location": "Manchester"}.

        ``country`` is ignored (always GB); ``city`` is used as the location filter when the query has none.
        """
        if not self.available():
            logger.info("companies_house skipped: no API key")
            return []
        sic_codes = [str(c) for c in (query.get("sic_codes") or [])]
        if not sic_codes:
            logger.warning("companies_house: query has no sic_codes")
            return []
        window = int(query.get("incorporated_within_days") or DEFAULT_WINDOW_DAYS)
        params: dict[str, Any] = {
            "sic_codes": ",".join(sic_codes),
            "incorporated_from": (date.today() - timedelta(days=window)).isoformat(),
            "company_status": "active",
            "size": PAGE_SIZE,
        }
        location = query.get("location") or city
        if location:
            params["location"] = location

        leads: list[RawLead] = []
        client = self._client or make_client()
        try:
            for page in range(MAX_PAGES):
                page_params = dict(params, start_index=page * PAGE_SIZE)
                try:
                    resp = await request(client, "GET", ADVANCED_SEARCH_URL, params=page_params, auth=self._auth())
                except httpx.HTTPError as exc:
                    logger.warning("companies_house search failed: %s", exc)
                    break
                items = resp.json().get("items") or []
                if not items:
                    break
                for item in items:
                    try:
                        lead = self._to_lead(item)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("companies_house: skipping malformed company: %s", exc)
                        continue
                    if lead is not None:
                        leads.append(lead)
                        if len(leads) >= limit:
                            break
                if len(leads) >= limit or len(items) < PAGE_SIZE:
                    break
        finally:
            if self._client is None:
                await client.aclose()
        logger.info("companies_house: %d new companies for SIC %s", len(leads), sic_codes)
        return leads

    def _to_lead(self, item: dict[str, Any]) -> RawLead | None:
        name = item.get("company_name")
        number = item.get("company_number")
        if not name or not number:
            return None
        addr = item.get("registered_office_address") or {}
        created = item.get("date_of_creation") or "unknown date"
        return RawLead(
            name=name,
            country=self.country,
            source=self.name,
            city=addr.get("locality"),
            region=addr.get("region"),
            address=_flatten_address(addr),
            founded_year=int(created[:4]) if created[:4].isdigit() else None,
            source_ref=number,
            signal=f"Newly incorporated UK company ({created})",
            signal_strength=NEW_COMPANY_STRENGTH,
            raw={"company_number": number, "sic_codes": item.get("sic_codes") or [], "company_type": item.get("company_type"),
                 "date_of_creation": item.get("date_of_creation"), "company_status": item.get("company_status")},
        )

    async def officers(self, company_number: str) -> list[RawContact]:
        """Return the active directors of a company as decision-maker contacts (no emails from this API)."""
        if not self.available() or not company_number:
            return []
        client = self._client or make_client()
        try:
            resp = await request(
                client, "GET", f"{BASE_URL}/company/{company_number}/officers",
                params={"items_per_page": 50, "register_type": "directors"}, auth=self._auth(),
            )
        except httpx.HTTPError as exc:
            logger.warning("companies_house officers failed for %s: %s", company_number, exc)
            return []
        finally:
            if self._client is None:
                await client.aclose()

        contacts: list[RawContact] = []
        for item in resp.json().get("items") or []:
            try:
                if item.get("resigned_on") or (item.get("officer_role") or "").lower() not in DIRECTOR_ROLES:
                    continue
                raw_name = item.get("name")
                if not raw_name:
                    continue
                full, first, last = _split_officer_name(raw_name)
                contacts.append(RawContact(full_name=full, first_name=first, last_name=last, title="Director", is_decision_maker=True))
            except Exception as exc:  # noqa: BLE001
                logger.warning("companies_house: skipping malformed officer: %s", exc)
        return contacts


async def officers(company_number: str) -> list[RawContact]:
    """Module-level convenience wrapper around CompaniesHouseSource.officers using default settings."""
    return await CompaniesHouseSource().officers(company_number)
