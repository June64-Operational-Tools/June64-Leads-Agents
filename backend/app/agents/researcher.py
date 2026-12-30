"""Researcher: enriches new companies (website profile, decision-maker contact, verified email)."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, is_dataclass
from typing import Any

from .. import db
from ..utils.text import is_free_mail, normalize_domain

log = logging.getLogger("agents.researcher")
CONCURRENCY = 8
BATCH = 60


def _as_dict(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {}
    if is_dataclass(obj):
        return asdict(obj)
    return dict(obj)


async def research_one(company: dict[str, Any]) -> str:
    """Returns the resulting status: researched | rejected."""
    from ..enrich.email_finder import find_contacts
    from ..enrich.verifier import verify
    from ..enrich.website import fetch_site_profile

    site: dict[str, Any] = {}
    website = company.get("website")
    if not website and not company.get("domain"):
        # No web presence AND no email already attached -> no way to reach them. Cheap reject, no network calls.
        # Sources like Apollo deliver contacts without a website field, so check for those first.
        if not await db.fetchval(
                "select 1 from contacts where company_id=$1 and email is not null and not unsubscribed limit 1", company["id"]):
            await db.set_company_status(company["id"], "rejected", judge_reason="No website and no email: unreachable")
            await db.bump("rejected")
            return "rejected"
    if website:
        try:
            site = _as_dict(await fetch_site_profile(website))
        except Exception as e:  # noqa: BLE001
            log.debug("site fetch failed %s: %s", website, e)
            site = {"ok": False, "error": str(e)[:200]}
    domain = company.get("domain") or normalize_domain(site.get("final_url") or website)

    # existing contacts (e.g. from Apollo) first
    existing = await db.fetch("select * from contacts where company_id=$1", company["id"])
    found: list[dict[str, Any]] = []
    if domain:
        try:
            found = [_as_dict(f) for f in await find_contacts(domain, company["name"], site.get("emails") or [], company["country"], max_results=3)]
        except Exception as e:  # noqa: BLE001
            log.debug("find_contacts failed %s: %s", domain, e)

    # verify + store (personal decision-maker first, then role addresses)
    usable = 0
    candidates: list[dict[str, Any]] = []
    for c in existing:
        if c.get("email") and c.get("email_status") in ("unverified", "unknown"):
            candidates.append({"id": c["id"], "email": c["email"]})
        elif c.get("email_status") in ("valid", "catch_all", "risky"):
            usable += 1
    for f in found:
        email = (f.get("email") or "").lower()
        if not email or (is_free_mail(email) and company["country"] not in ("US", "CA", "AU", "NZ")):
            continue
        cid = await db.upsert_contact(company["id"], {
            "email": email, "first_name": f.get("first_name"), "last_name": f.get("last_name"), "full_name": f.get("full_name"),
            "title": f.get("title"), "linkedin_url": f.get("linkedin_url"), "email_source": f.get("source"),
            "is_decision_maker": bool(f.get("title")) and not f.get("is_role", False), "language": site.get("language")})
        candidates.append({"id": cid, "email": email})

    for cand in candidates[:4]:
        try:
            vr = _as_dict(await verify(cand["email"]))
        except Exception as e:  # noqa: BLE001
            vr = {"status": "unknown", "reason": str(e)[:100]}
        status = vr.get("status", "unknown")
        await db.execute("update contacts set email_status=$2, email_checked_at=now() where id=$1", cand["id"], status)
        if status in ("valid", "catch_all", "risky", "unknown"):
            usable += 1

    tech = site.get("tech") or []
    await db.execute(
        """update companies set domain=coalesce(domain,$2), description=coalesce(description,$3), language=coalesce($4, language),
                  tech_stack=$5, raw = raw || jsonb_build_object('site', $6::jsonb) where id=$1""",
        company["id"], domain, (site.get("description") or "")[:1000] or None, site.get("language"), tech,
        {k: site.get(k) for k in ("ok", "final_url", "title", "description", "language", "emails", "phone", "social", "has_online_booking",
                                   "has_chat_widget", "tech", "pages_fetched", "error", "text")})
    if usable == 0:
        await db.set_company_status(company["id"], "rejected", judge_reason="No contactable business email found")
        await db.bump("rejected")
        return "rejected"
    await db.set_company_status(company["id"], "researched")
    await db.bump("researched")
    return "researched"


async def run(batch: int = BATCH) -> dict[str, Any]:
    if await db.get_setting("paused", False):
        return {"paused": True}
    rows = await db.fetch(
        """select * from companies where status='new'
           order by (website is not null or domain is not null
                     or exists(select 1 from contacts k where k.company_id=companies.id and k.email is not null)) desc,
                    signal_strength desc, created_at asc limit $1""", batch)
    sem = asyncio.Semaphore(CONCURRENCY)
    out = {"processed": 0, "researched": 0, "rejected": 0, "errors": 0}

    async def one(c: dict[str, Any]) -> None:
        async with sem:
            try:
                st = await research_one(c)
                out[st] += 1
            except Exception as e:  # noqa: BLE001
                out["errors"] += 1
                log.warning("research failed %s: %s", c.get("name"), e)
            out["processed"] += 1

    await asyncio.gather(*(one(c) for c in rows))
    return out
