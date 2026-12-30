"""Judge: LLM qualification. Only genuine, payable, fitting businesses pass."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .. import db
from ..config import is_country_allowed, services_cfg
from ..llm.prompts import JUDGE_SCHEMA, JUDGE_SYSTEM, judge_user
from ..llm.router import get_llm

log = logging.getLogger("agents.judge")
CONCURRENCY = 6
BATCH = 80
PASS_SCORE = 55
VALID_OFFERS = set(services_cfg().get("services", {}).keys())


def hard_rules(company: dict[str, Any], contacts: list[dict[str, Any]]) -> str | None:
    """Cheap deterministic rejections before spending an LLM call."""
    if not is_country_allowed(company.get("country")):
        return "Country outside target policy"
    if not any(c.get("email") and c.get("email_status") in ("valid", "catch_all", "risky", "unknown") for c in contacts):
        return "No usable email"
    name = (company.get("name") or "").lower()
    for bad in ("council", "nhs ", "university", "ministry", "government", "gov.", "police", "automation agency", "ai agency"):
        if bad in name:
            return f"Excluded type: {bad.strip()}"
    return None


async def judge_one(company: dict[str, Any]) -> str:
    contacts = await db.fetch("select full_name, title, email, email_status, is_decision_maker from contacts where company_id=$1", company["id"])
    reason = hard_rules(company, contacts)
    if reason:
        await db.set_company_status(company["id"], "rejected", judge_reason=reason, judge_score=0, judge_fit="none")
        await db.bump("rejected")
        return "rejected"
    site = (company.get("raw") or {}).get("site") or {}
    res = await get_llm().complete(JUDGE_SYSTEM, judge_user(company, site, contacts), schema_hint=JUDGE_SCHEMA, tier="smart", max_tokens=700, temperature=0.1)
    d = res.data or {}
    score = int(d.get("score") or 0)
    fit = d.get("fit") or ("strong" if score >= 75 else "medium" if score >= PASS_SCORE else "weak" if score >= 35 else "none")
    offer = d.get("offer") if d.get("offer") in VALID_OFFERS else (company.get("raw") or {}).get("segment_service") or "automation"
    pains = [str(p)[:160] for p in (d.get("pain_points") or [])][:4]
    why = (d.get("why_them") or "")[:600]
    passed = score >= PASS_SCORE and fit in ("strong", "medium")
    await db.execute(
        """update companies set status=$2, judge_score=$3, judge_fit=$4, judge_reason=$5, suggested_offer=$6, pain_points=$7,
                  language=coalesce($8, language), raw = raw || jsonb_build_object('judge', $9::jsonb) where id=$1""",
        company["id"], "qualified" if passed else "rejected", score, fit, why, offer, pains, d.get("language_hint"),
        {k: d.get(k) for k in ("segment", "package", "red_flags", "decision_maker_hint")})
    await db.bump("qualified" if passed else "rejected")
    if passed:
        await db.bump_json("by_service", offer)
        if company.get("search_plan_id"):
            await db.execute("update search_plans set qualified_total=qualified_total+1 where id=$1", company["search_plan_id"])
    await db.log_event("company", company["id"], "judged", {"score": score, "fit": fit, "offer": offer, "provider": res.provider})
    return "qualified" if passed else "rejected"


async def run(batch: int = BATCH) -> dict[str, Any]:
    if await db.get_setting("paused", False):
        return {"paused": True}
    rows = await db.fetch("select * from companies where status='researched' order by signal_strength desc, created_at asc limit $1", batch)
    sem = asyncio.Semaphore(CONCURRENCY)
    out = {"processed": 0, "qualified": 0, "rejected": 0, "errors": 0}

    async def one(c: dict[str, Any]) -> None:
        async with sem:
            try:
                out[await judge_one(c)] += 1
            except Exception as e:  # noqa: BLE001
                out["errors"] += 1
                log.warning("judge failed %s: %s", c.get("name"), e)
            out["processed"] += 1

    await asyncio.gather(*(one(c) for c in rows))
    out["llm"] = get_llm().usage.by_provider
    return out
