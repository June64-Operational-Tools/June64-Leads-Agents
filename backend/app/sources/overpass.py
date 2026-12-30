"""OpenStreetMap source: Nominatim geocoding + Overpass API queries by tag. Free, no key required."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from app.sources._http import make_client, request
from app.sources.base import RawLead
from app.utils.text import normalize_domain

logger = logging.getLogger("sources.overpass")

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "June64LeadGen/1.0 (hello@june64.uk)"
NOMINATIM_MIN_INTERVAL = 1.0  # Nominatim usage policy: max 1 request per second
DEFAULT_RADIUS_M = 8000
OVERPASS_TIMEOUT_S = 60
BASE_SIGNAL = "Found on OpenStreetMap"
BASE_STRENGTH = 10
NO_WEBSITE_BONUS = 30

_nominatim_lock = asyncio.Lock()
_nominatim_last_call = 0.0


async def geocode(client: httpx.AsyncClient, place: str) -> tuple[float, float] | None:
    """Resolve a free-text place to (lat, lon) via Nominatim, throttled to one request per second."""
    global _nominatim_last_call
    async with _nominatim_lock:
        wait = NOMINATIM_MIN_INTERVAL - (time.monotonic() - _nominatim_last_call)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            resp = await request(
                client,
                "GET",
                NOMINATIM_URL,
                params={"q": place, "format": "json", "limit": 1},
                headers={"User-Agent": USER_AGENT},
            )
        except httpx.HTTPError as exc:
            logger.warning("nominatim geocode failed for %r: %s", place, exc)
            return None
        finally:
            _nominatim_last_call = time.monotonic()
    results = resp.json()
    if not results:
        return None
    try:
        return float(results[0]["lat"]), float(results[0]["lon"])
    except (KeyError, TypeError, ValueError):
        return None


def build_overpass_query(tags: list[list[str]], lat: float, lon: float, radius_m: int) -> str:
    """Build an Overpass QL union of node/way lookups for each [key, value] tag pair around a point."""
    clauses = []
    for key, value in tags:
        selector = f'["{key}"="{value}"](around:{radius_m},{lat},{lon})'
        clauses.append(f"node{selector};")
        clauses.append(f"way{selector};")
    return f"[out:json][timeout:{OVERPASS_TIMEOUT_S}];(" + "".join(clauses) + ");out center tags;"


def _address(tags: dict[str, str]) -> str | None:
    street = " ".join(x for x in (tags.get("addr:housenumber"), tags.get("addr:street")) if x)
    parts = [p for p in (street, tags.get("addr:postcode"), tags.get("addr:city")) if p]
    return ", ".join(parts) or None


class OverpassSource:
    """Businesses tagged in OpenStreetMap within a radius of a city centre."""

    name = "overpass"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def available(self) -> bool:
        return True

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Search {"tags": [["amenity", "dentist"], ["healthcare", "dentist"]], "radius_m": 8000} around ``city``."""
        tags = [list(t) for t in (query.get("tags") or []) if len(t) == 2]
        if not tags:
            logger.warning("overpass: query has no tags")
            return []
        place = query.get("location") or city
        if not place:
            logger.warning("overpass: no city to geocode")
            return []
        radius_m = int(query.get("radius_m") or DEFAULT_RADIUS_M)

        client = self._client or make_client(timeout=httpx.Timeout(connect=10.0, read=90.0, write=30.0, pool=10.0))
        try:
            coords = await geocode(client, f"{place}, {country}" if country else place)
            if coords is None:
                logger.warning("overpass: could not geocode %r", place)
                return []
            ql = build_overpass_query(tags, coords[0], coords[1], radius_m)
            try:
                resp = await request(client, "POST", OVERPASS_URL, data={"data": ql}, headers={"User-Agent": USER_AGENT})
            except httpx.HTTPError as exc:
                logger.warning("overpass request failed: %s", exc)
                return []
            elements = resp.json().get("elements") or []
        finally:
            if self._client is None:
                await client.aclose()

        leads: list[RawLead] = []
        for el in elements:
            try:
                lead = self._to_lead(el, country, city)
            except Exception as exc:  # noqa: BLE001
                logger.warning("overpass: skipping malformed element: %s", exc)
                continue
            if lead is not None:
                leads.append(lead)
                if len(leads) >= limit:
                    break
        logger.info("overpass: %d leads for %s near %r", len(leads), tags, place)
        return leads

    def _to_lead(self, el: dict[str, Any], country: str, city: str | None) -> RawLead | None:
        tags: dict[str, str] = el.get("tags") or {}
        name = tags.get("name")
        if not name:
            return None
        website = tags.get("website") or tags.get("contact:website")
        domain = normalize_domain(website)
        signal, strength = BASE_SIGNAL, BASE_STRENGTH
        if not domain:
            signal, strength = f"{BASE_SIGNAL}; No website listed", BASE_STRENGTH + NO_WEBSITE_BONUS
        category = next((tags[k] for k in ("amenity", "healthcare", "shop", "office", "craft") if k in tags), None)
        return RawLead(
            name=name,
            country=(country or "").upper(),
            source=self.name,
            website=website if domain else None,
            domain=domain,
            city=tags.get("addr:city") or city,
            category=category,
            phone=tags.get("phone") or tags.get("contact:phone"),
            address=_address(tags),
            source_ref=f"{el.get('type')}/{el.get('id')}",
            signal=signal,
            signal_strength=strength,
            raw={"osm_tags": tags, "lat": el.get("lat") or (el.get("center") or {}).get("lat"),
                 "lon": el.get("lon") or (el.get("center") or {}).get("lon")},
        )
