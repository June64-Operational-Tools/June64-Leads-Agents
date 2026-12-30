"""Google Places API (New) Text Search source."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.sources._signals import maps_signal
from app.sources.base import RawLead
from app.utils.text import normalize_domain

logger = logging.getLogger("sources.google_places")

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,places.websiteUri,places.nationalPhoneNumber,"
    "places.internationalPhoneNumber,places.rating,places.userRatingCount,places.primaryType,"
    "places.primaryTypeDisplayName,places.businessStatus,places.addressComponents,places.regularOpeningHours,"
    "places.reviews,nextPageToken"
)
PAGE_SIZE = 20


def _component(components: list[dict[str, Any]], kind: str, short: bool = False) -> str | None:
    for comp in components:
        if kind in comp.get("types", []):
            return comp.get("shortText" if short else "longText") or None
    return None


def _place_to_lead(place: dict[str, Any], fallback_country: str) -> RawLead | None:
    """Map one Places API result to a RawLead; returns None when the place should be skipped."""
    if place.get("businessStatus", "OPERATIONAL") != "OPERATIONAL":
        return None
    name = (place.get("displayName") or {}).get("text")
    if not name:
        return None

    components = place.get("addressComponents") or []
    country = (_component(components, "country", short=True) or fallback_country or "").upper()
    website_uri = place.get("websiteUri")
    domain = normalize_domain(website_uri)
    website = website_uri if domain else None
    rating = place.get("rating")
    review_count = place.get("userRatingCount")
    reviews = [
        ((r.get("text") or {}).get("text") or "", r.get("rating"))
        for r in (place.get("reviews") or [])
    ]
    signal, strength = maps_signal(website, rating, review_count, reviews, bool(place.get("regularOpeningHours")))

    return RawLead(
        name=name,
        country=country,
        source=GooglePlacesSource.name,
        website=website,
        domain=domain,
        city=_component(components, "locality") or _component(components, "postal_town"),
        region=_component(components, "administrative_area_level_1"),
        category=(place.get("primaryTypeDisplayName") or {}).get("text") or place.get("primaryType"),
        phone=place.get("internationalPhoneNumber") or place.get("nationalPhoneNumber"),
        address=place.get("formattedAddress"),
        google_place_id=place.get("id"),
        rating=float(rating) if rating is not None else None,
        review_count=int(review_count) if review_count is not None else None,
        source_ref=place.get("id"),
        signal=signal,
        signal_strength=strength,
        raw={"website_uri": website_uri, "primary_type": place.get("primaryType"), "review_count_scanned": len(reviews)},
    )


class GooglePlacesSource:
    """Local businesses from Google Places Text Search, scored for 'needs a voice agent / automation' signals."""

    name = "google_places"

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = client

    def available(self) -> bool:
        return bool(self._settings.google_places_api_key)

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Run a text search such as {"text": "dentist in Manchester", "min_rating": 4.0, "min_reviews": 20}.

        Paginates with nextPageToken until ``limit`` leads are collected. Only OPERATIONAL places are returned,
        and places below min_rating / min_reviews are dropped client-side.
        """
        if not self.available():
            logger.info("google_places skipped: no API key")
            return []
        text = query.get("text")
        if not text:
            logger.warning("google_places: query has no 'text'")
            return []
        min_rating = query.get("min_rating")
        min_reviews = query.get("min_reviews")

        headers = {"X-Goog-Api-Key": self._settings.google_places_api_key, "X-Goog-FieldMask": FIELD_MASK}
        body: dict[str, Any] = {"textQuery": text, "pageSize": min(PAGE_SIZE, max(limit, 1))}
        if query.get("included_type"):
            body["includedType"] = query["included_type"]
        if country:
            body["regionCode"] = country.lower()
        if min_rating:
            body["minRating"] = float(min_rating)

        leads: list[RawLead] = []
        page_token: str | None = None
        client = self._client or make_client()
        try:
            while len(leads) < limit:
                payload = dict(body, **({"pageToken": page_token} if page_token else {}))
                try:
                    resp = await request(client, "POST", SEARCH_URL, json=payload, headers=headers)
                except httpx.HTTPError as exc:
                    logger.warning("google_places request failed: %s", exc)
                    break
                data = resp.json()
                for place in data.get("places", []):
                    try:
                        lead = _place_to_lead(place, country)
                    except Exception as exc:  # noqa: BLE001 - a bad record must not kill the batch
                        logger.warning("google_places: skipping malformed place: %s", exc)
                        continue
                    if lead is None:
                        continue
                    if min_rating and lead.rating is not None and lead.rating < float(min_rating):
                        continue
                    if min_reviews and (lead.review_count or 0) < int(min_reviews):
                        continue
                    leads.append(lead)
                    if len(leads) >= limit:
                        break
                page_token = data.get("nextPageToken")
                if not page_token:
                    break
        finally:
            if self._client is None:
                await client.aclose()
        logger.info("google_places: %d leads for %r", len(leads), text)
        return leads
