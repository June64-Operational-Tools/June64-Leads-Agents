"""Strategist: turns policy (countries, segments, cities) into concrete search plans and re-prioritises them weekly."""
from __future__ import annotations

import json
import logging
from typing import Any

from .. import db
from ..config import CONFIG_DIR, countries_cfg, language_policy_for

log = logging.getLogger("agents.strategist")

TIER_SHARE_ORDER = ["tier1_english_primary", "tier2_europe_english_friendly", "tier3_europe_localised", "tier4_other_developed"]


def _seed() -> dict[str, Any]:
    p = CONFIG_DIR / "search_seed.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _places_term(seg: dict[str, Any], country: str) -> str | None:
    terms = seg.get("places_terms") or {}
    if not terms:
        return None
    lang = language_policy_for(country).get("native", "en")
    return terms.get(lang) or terms.get("en")


def generate_plans(available_sources: list[str]) -> list[dict[str, Any]]:
    """Pure function: build the plan list from config. Priority = segment priority + tier offset."""
    seed = _seed()
    cities, segments = seed.get("cities", {}), seed.get("segments", {})
    tiers = countries_cfg().get("tiers", {})
    plans: list[dict[str, Any]] = []
    for ti, tier_name in enumerate(TIER_SHARE_ORDER):
        tier = tiers.get(tier_name, {})
        n_cities = {0: 6, 1: 3, 2: 2, 3: 1}[ti]
        for country in tier.get("countries", []):
            city_list = cities.get(country, [])[:n_cities]
            for seg_key, seg in segments.items():
                base_prio = int(seg.get("priority", 5)) + ti
                service = seg["service"]
                term = _places_term(seg, country)
                # ---- local businesses: places sources per city
                if term:
                    for city in city_list:
                        if "google_places" in available_sources:
                            plans.append(dict(name=f"{seg_key} · {city} · Google Places", source="google_places", country=country, city=city, service=service,
                                              priority=base_prio, cadence_hours=24 * 7,
                                              query={"text": f"{term} in {city}", "min_rating": 3.8, "min_reviews": 10, "segment": seg_key}))
                        if "serper_places" in available_sources:
                            plans.append(dict(name=f"{seg_key} · {city} · Serper Places", source="serper_places", country=country, city=city, service=service,
                                              priority=base_prio + 1, cadence_hours=24 * 7, query={"q": f"{term} {city}", "segment": seg_key}))
                        if "overpass" in available_sources and seg.get("overpass_tags"):
                            plans.append(dict(name=f"{seg_key} · {city} · OpenStreetMap", source="overpass", country=country, city=city, service=service,
                                              priority=base_prio + 3, cadence_hours=24 * 30, query={"tags": seg["overpass_tags"], "radius_m": 8000, "segment": seg_key}))
                        if "apify_maps" in available_sources and ti == 0 and base_prio <= 2:
                            plans.append(dict(name=f"{seg_key} · {city} · Apify Maps", source="apify_maps", country=country, city=city, service=service,
                                              priority=base_prio + 2, cadence_hours=24 * 30, query={"text": term, "segment": seg_key}))
                # ---- intent: job posts (English-speaking tiers mostly)
                if "serper_jobs" in available_sources and seg.get("job_roles") and ti <= 1:
                    for role in seg["job_roles"][:2]:
                        loc = city_list[0] if city_list else country
                        plans.append(dict(name=f"{seg_key} · hiring {role} · {country}", source="serper_jobs", country=country, city=None, service=service,
                                          priority=max(1, base_prio - 1), cadence_hours=24 * 3,
                                          query={"role": role, "location": loc if ti == 0 else country, "sites": ["linkedin.com/jobs", "indeed.com"], "segment": seg_key}))
                # ---- B2B database: apollo for startup/ecom/agency/coach
                if "apollo" in available_sources and seg.get("apollo"):
                    q = dict(seg["apollo"])
                    q["locations"] = [country_name(country)]
                    q["segment"] = seg_key
                    plans.append(dict(name=f"{seg_key} · Apollo · {country}", source="apollo", country=country, city=None, service=service,
                                      priority=base_prio, cadence_hours=24 * 7, query=q))
                # ---- ads: brands spending on creatives
                if "meta_ads" in available_sources and seg.get("meta_terms") and seg_key in ("ecommerce", "coach", "dental", "letting"):
                    plans.append(dict(name=f"{seg_key} · Meta ads · {country}", source="meta_ads", country=country, city=None, service=service,
                                      priority=base_prio + 1, cadence_hours=24 * 7, query={"search_terms": seg["meta_terms"], "min_ads": 2, "segment": seg_key}))
            # ---- UK registry: new companies by SIC
            if country == "GB" and "companies_house" in available_sources:
                for seg_key, seg in segments.items():
                    if seg.get("sic_codes"):
                        plans.append(dict(name=f"{seg_key} · new UK companies", source="companies_house", country="GB", city=None, service=seg["service"],
                                          priority=int(seg.get("priority", 5)) + 1, cadence_hours=24 * 7,
                                          query={"sic_codes": seg["sic_codes"], "incorporated_within_days": 120, "segment": seg_key}))
    return plans


_COUNTRY_NAMES = {"US": "United States", "GB": "United Kingdom", "CA": "Canada", "AU": "Australia", "NZ": "New Zealand", "IE": "Ireland", "DE": "Germany",
                  "NL": "Netherlands", "SE": "Sweden", "DK": "Denmark", "NO": "Norway", "FI": "Finland", "CH": "Switzerland", "AT": "Austria", "BE": "Belgium",
                  "LU": "Luxembourg", "FR": "France", "ES": "Spain", "IT": "Italy", "PT": "Portugal", "AE": "United Arab Emirates", "SG": "Singapore",
                  "IL": "Israel", "JP": "Japan", "KR": "South Korea", "HK": "Hong Kong", "QA": "Qatar", "SA": "Saudi Arabia"}


def country_name(iso2: str) -> str:
    return _COUNTRY_NAMES.get(iso2.upper(), iso2)


async def run(available_sources: list[str] | None = None) -> dict[str, Any]:
    """Seed missing plans (idempotent by name) and rebalance priorities from results."""
    if available_sources is None:
        from ..sources.registry import available_sources as _avail
        available_sources = _avail()
    plans = generate_plans(available_sources)
    existing = {r["name"] for r in await db.fetch("select name from search_plans")}
    new = [p for p in plans if p["name"] not in existing]
    if new:
        await db.executemany(
            """insert into search_plans(name, source, query, country, city, service, priority, cadence_hours)
               values($1,$2,$3,$4,$5,$6,$7,$8)""",
            [(p["name"], p["source"], p["query"], p["country"], p["city"], p["service"], p["priority"], p["cadence_hours"]) for p in new])
    # rebalance: plans that produced qualified leads move up, dead plans move down (bounded 1..9)
    await db.execute(
        """update search_plans set priority = greatest(1, least(9,
             priority
             - case when qualified_total >= 10 then 1 else 0 end
             - case when booked_total   >= 1  then 2 else 0 end
             + case when results_total  >= 80 and qualified_total = 0 then 2 else 0 end))
           where last_run_at is not null""")
    total = await db.fetchval("select count(*) from search_plans where enabled")
    return {"generated": len(plans), "inserted": len(new), "enabled_total": total, "sources": available_sources}
