"""Scout: runs due search plans across lead sources, normalises results, stores new companies/contacts."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from .. import db
from ..config import get_settings, is_country_allowed
from ..sources.base import RawLead
from ..utils.text import normalize_domain, website_from

log = logging.getLogger("agents.scout")

PER_PLAN_LIMIT = {"google_places": 40, "serper_places": 40, "overpass": 60, "apify_maps": 40, "apollo": 25, "companies_house": 50, "serper_jobs": 20, "meta_ads": 40}


def normalise(lead: RawLead, plan: dict[str, Any]) -> dict[str, Any] | None:
    """RawLead -> companies row dict. Returns None if the lead must be dropped (country policy / junk)."""
    country = (lead.country or plan["country"] or "").upper()
    if not is_country_allowed(country):
        return None
    name = (lead.name or "").strip()
    if len(name) < 2:
        return None
    website = website_from(lead.website)
    domain = lead.domain or normalize_domain(website)
    raw = dict(lead.raw or {})
    raw["segment"] = plan["query"].get("segment")
    return dict(
        name=name[:200], domain=domain, website=website, country=country, region=lead.region, city=lead.city or plan.get("city"),
        industry=lead.industry, category=lead.category, source=lead.source, source_ref=lead.source_ref, search_plan_id=plan["id"],
        signal=lead.signal, signal_strength=max(0, min(100, int(lead.signal_strength or 0))), google_place_id=lead.google_place_id,
        rating=lead.rating, review_count=lead.review_count, phone=lead.phone, address=lead.address, employee_count=lead.employee_count,
        founded_year=lead.founded_year, tech_stack=[], description=lead.description, language=lead.language, raw=raw,
    )


async def _run_plan(plan: dict[str, Any], source: Any, sem: asyncio.Semaphore) -> dict[str, int]:
    stats = {"found": 0, "new": 0, "dropped": 0, "contacts": 0}
    limit = PER_PLAN_LIMIT.get(plan["source"], 30)
    async with sem:
        try:
            leads = await source.search(plan["query"], plan["country"], plan.get("city"), limit)
        except Exception as e:  # noqa: BLE001
            log.warning("plan %s failed: %s", plan["name"], e)
            await db.execute("update search_plans set last_run_at=now() where id=$1", plan["id"])
            return stats
    for lead in leads:
        stats["found"] += 1
        row = normalise(lead, plan)
        if row is None:
            stats["dropped"] += 1
            continue
        try:
            cid, created = await db.upsert_company(row)
        except Exception as e:  # noqa: BLE001
            log.warning("upsert failed for %s: %s", row.get("name"), e)
            continue
        if created:
            stats["new"] += 1
            await db.bump("found")
            await db.bump_json("by_country", row["country"])
            await db.bump_json("by_source", row["source"])
        for c in lead.contacts:
            try:
                await db.upsert_contact(cid, asdict(c))
                stats["contacts"] += 1
            except Exception as e:  # noqa: BLE001
                log.debug("contact upsert skipped: %s", e)
    await db.execute("update search_plans set last_run_at=now(), results_total=results_total+$2 where id=$1", plan["id"], stats["new"])
    return stats


async def run(max_plans: int | None = None, only_sources: list[str] | None = None) -> dict[str, Any]:
    """Run due plans ordered by priority until the daily discovery target is reached."""
    from ..sources.registry import get_source
    s = get_settings()
    if await db.get_setting("paused", False):
        return {"paused": True}
    found_today = await db.fetchval("select coalesce(found,0) from metrics_daily where day=current_date") or 0
    remaining = max(0, s.scout_daily_target - found_today)
    if remaining == 0 and max_plans is None:
        return {"found_today": found_today, "skipped": "daily target reached"}
    rows = await db.fetch(
        """select * from search_plans where enabled
             and (last_run_at is null or last_run_at < now() - (cadence_hours || ' hours')::interval)
             %s
           order by priority asc, last_run_at asc nulls first limit $1"""
        % ("and source = any($2)" if only_sources else ""),
        *( [max_plans or 40, only_sources] if only_sources else [max_plans or 40] ))
    sem = asyncio.Semaphore(4)
    totals = {"plans": 0, "found": 0, "new": 0, "dropped": 0, "contacts": 0}
    tasks = []
    for plan in rows:
        src = get_source(plan["source"])
        if src is None or not src.available():
            continue
        tasks.append(_run_plan(plan, src, sem))
    for coro in asyncio.as_completed(tasks):
        st = await coro
        totals["plans"] += 1
        for k in ("found", "new", "dropped", "contacts"):
            totals[k] += st[k]
        if totals["new"] >= remaining and max_plans is None:
            break
    totals["ran_at"] = datetime.now(timezone.utc).isoformat()
    return totals
