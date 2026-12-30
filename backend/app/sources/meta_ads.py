"""Meta Ad Library source: advertisers currently running ads (they already pay for creatives)."""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.sources.base import RawLead
from app.utils.text import normalize_domain

logger = logging.getLogger("sources.meta_ads")

ADS_ARCHIVE_URL = "https://graph.facebook.com/v21.0/ads_archive"
FIELDS = ("page_name,page_id,ad_creative_link_captions,ad_creative_link_titles,ad_delivery_start_time,"
          "publisher_platforms,ad_snapshot_url")
PAGE_LIMIT = 100
MAX_PAGES = 5
DEFAULT_MIN_ADS = 2
BASE_STRENGTH = 60
PER_AD_BONUS = 5
MAX_COUNTED_ADS = 4


def _group_ads(ads: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Aggregate raw ad records by page_id: ad count, earliest start date, link domains, platforms."""
    groups: dict[str, dict[str, Any]] = {}
    for ad in ads:
        page_id = ad.get("page_id")
        if not page_id:
            continue
        g = groups.setdefault(str(page_id), {"page_name": ad.get("page_name"), "count": 0, "since": None, "domains": [],
                                             "platforms": set(), "snapshot_url": ad.get("ad_snapshot_url"), "titles": []})
        g["count"] += 1
        g["page_name"] = g["page_name"] or ad.get("page_name")
        start = ad.get("ad_delivery_start_time")
        if start and (g["since"] is None or start < g["since"]):
            g["since"] = start
        for caption in ad.get("ad_creative_link_captions") or []:
            domain = normalize_domain(caption)
            if domain and domain not in g["domains"]:
                g["domains"].append(domain)
        g["platforms"].update(ad.get("publisher_platforms") or [])
        g["titles"].extend(t for t in (ad.get("ad_creative_link_titles") or []) if t)
    return groups


class MetaAdsSource:
    """Pages with multiple active ads in the Meta Ad Library matching a search term."""

    name = "meta_ads"

    def __init__(self, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = client

    def available(self) -> bool:
        return bool(self._settings.meta_ads_token)

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]:
        """Search {"search_terms": "dentist", "min_ads": 2}; ads are grouped per advertiser page."""
        if not self.available():
            logger.info("meta_ads skipped: no token")
            return []
        terms = query.get("search_terms")
        if not terms:
            logger.warning("meta_ads: query has no search_terms")
            return []
        min_ads = int(query.get("min_ads") or DEFAULT_MIN_ADS)
        params: dict[str, Any] = {
            "access_token": self._settings.meta_ads_token,
            "search_terms": terms,
            "ad_reached_countries": json.dumps([(country or "GB").upper()]),
            "ad_active_status": "ACTIVE",
            "ad_type": "ALL",
            "fields": FIELDS,
            "limit": PAGE_LIMIT,
        }

        ads: list[dict[str, Any]] = []
        client = self._client or make_client()
        try:
            url, req_params = ADS_ARCHIVE_URL, params
            for _ in range(MAX_PAGES):
                try:
                    resp = await request(client, "GET", url, params=req_params)
                except httpx.HTTPError as exc:
                    logger.warning("meta_ads request failed: %s", exc)
                    break
                data = resp.json()
                ads.extend(data.get("data") or [])
                next_url = (data.get("paging") or {}).get("next")
                if not next_url:
                    break
                url, req_params = next_url, None  # paging.next is a fully-qualified URL including the token
        finally:
            if self._client is None:
                await client.aclose()

        leads: list[RawLead] = []
        for page_id, g in sorted(_group_ads(ads).items(), key=lambda kv: kv[1]["count"], reverse=True):
            if g["count"] < min_ads:
                continue
            try:
                leads.append(self._to_lead(page_id, g, country))
            except Exception as exc:  # noqa: BLE001
                logger.warning("meta_ads: skipping malformed page group %s: %s", page_id, exc)
                continue
            if len(leads) >= limit:
                break
        logger.info("meta_ads: %d advertisers for %r in %s", len(leads), terms, country)
        return leads

    def _to_lead(self, page_id: str, g: dict[str, Any], country: str) -> RawLead:
        n = g["count"]
        since = (g["since"] or "")[:10] or "unknown date"
        domain = g["domains"][0] if g["domains"] else None
        return RawLead(
            name=g["page_name"] or f"Facebook page {page_id}",
            country=(country or "").upper(),
            source=self.name,
            website=f"https://{domain}" if domain else None,
            domain=domain,
            source_ref=page_id,
            signal=f"Running {n} active ads since {since}",
            signal_strength=min(BASE_STRENGTH + min(n, MAX_COUNTED_ADS) * PER_AD_BONUS, 100),
            raw={"page_id": page_id, "ad_count": n, "platforms": sorted(g["platforms"]), "snapshot_url": g["snapshot_url"],
                 "link_domains": g["domains"], "ad_titles": g["titles"][:5]},
        )
