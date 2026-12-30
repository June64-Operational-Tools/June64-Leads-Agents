"""Apify 'compass/crawler-google-places' actor run synchronously as a Google Maps source (includes reviews)."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.sources._signals import maps_signal
from app.sources.base import RawLead
from app.utils.text import normalize_domain

logger = logging.getLogger("sources.apify_maps")

ACTOR_ID = "compass~crawler-google-places"
RUN_SYNC_URL = f"https://api.apify.com/v2/acts/{ACTOR_ID}/run-sync-get-dataset-items"
RUN_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0)
MAX_REVIEWS = 5


class ApifyMapsSource:
    """Google Maps places scraped by Apify, with up to 5 reviews per place for pain-signal detection."""

    name = "apify_maps"

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = client

    def available(self) -> bool:
        return bool(self._settings.apify_token)

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Run the actor for {"text": "dentist"} in ``city, country`` and map the dataset items to leads."""
        if not self.available():
            logger.info("apify_maps skipped: no token")
            return []
        text = query.get("text")
        if not text:
            logger.warning("apify_maps: query has no 'text'")
            return []
        location = ", ".join(x for x in (city, country) if x)
        body = {
            "searchStringsArray": [text],
            "locationQuery": location,
            "maxCrawledPlacesPerSearch": max(limit, 1),
            "language": "en",
            "scrapeReviewsPersonalData": False,
            "maxReviews": MAX_REVIEWS,
        }
        client = self._client or make_client(timeout=RUN_TIMEOUT)
        try:
            resp = await request(client, "POST", RUN_SYNC_URL, params={"token": self._settings.apify_token}, json=body)
        except httpx.HTTPError as exc:
            logger.warning("apify_maps run failed: %s", exc)
            return []
        finally:
            if self._client is None:
                await client.aclose()

        items = resp.json()
        if not isinstance(items, list):
            logger.warning("apify_maps: unexpected dataset payload type %s", type(items).__name__)
            return []
        leads: list[RawLead] = []
        for item in items:
            try:
                lead = self._to_lead(item, country, city)
            except Exception as exc:  # noqa: BLE001
                logger.warning("apify_maps: skipping malformed item: %s", exc)
                continue
            if lead is not None:
                leads.append(lead)
                if len(leads) >= limit:
                    break
        logger.info("apify_maps: %d leads for %r in %r", len(leads), text, location)
        return leads

    def _to_lead(self, item: dict[str, Any], country: str, city: str | None) -> RawLead | None:
        name = item.get("title")
        if not name:
            return None
        if item.get("permanentlyClosed") or item.get("temporarilyClosed"):
            return None
        website = item.get("website")
        domain = normalize_domain(website)
        website = website if domain else None
        rating = item.get("totalScore")
        review_count = item.get("reviewsCount")
        reviews = [(r.get("text") or "", r.get("stars")) for r in (item.get("reviews") or [])]
        signal, strength = maps_signal(website, rating, review_count, reviews, bool(item.get("openingHours")))
        country_code = (item.get("countryCode") or country or "").upper()
        return RawLead(
            name=name,
            country=country_code,
            source=self.name,
            website=website,
            domain=domain,
            city=item.get("city") or city,
            region=item.get("state"),
            category=item.get("categoryName"),
            phone=item.get("phone"),
            address=item.get("address"),
            google_place_id=item.get("placeId"),
            rating=float(rating) if rating is not None else None,
            review_count=int(review_count) if review_count is not None else None,
            source_ref=item.get("placeId"),
            signal=signal,
            signal_strength=strength,
            raw={"url": item.get("url"), "website": item.get("website"), "reviews_scanned": len(reviews)},
        )
