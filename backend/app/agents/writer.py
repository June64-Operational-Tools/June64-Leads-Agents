"""Writer: decides language, prepares the free audit (hook), writes a 4-step personalised sequence, schedules it."""
from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .. import db
from ..config import company_cfg, compliance_footer, currency_for, get_settings, language_policy_for, services_cfg
from ..llm.prompts import (AUDIT_SYSTEM, LANGUAGE_SYSTEM, WRITER_SCHEMA, WRITER_SYSTEM, audit_user, language_user, writer_user)
from ..llm.router import get_llm
from .base import review_mode

log = logging.getLogger("agents.writer")
CONCURRENCY = 4
BATCH = 40

# rough GBP -> local multipliers for quoting ranges (rounded in copy). Updated by manager weekly if an FX source is configured.
FX = {"GBP": 1.0, "USD": 1.27, "EUR": 1.17, "CAD": 1.74, "AUD": 1.95, "NZD": 2.12, "CHF": 1.12, "SEK": 13.5, "DKK": 8.7, "NOK": 13.8,
      "AED": 4.66, "SGD": 1.7, "ILS": 4.7, "JPY": 195.0, "KRW": 1750.0, "HKD": 9.9, "QAR": 4.62, "SAR": 4.76}

COUNTRY_TZ = {"US": "America/New_York", "CA": "America/Toronto", "GB": "Europe/London", "IE": "Europe/Dublin", "AU": "Australia/Sydney",
              "NZ": "Pacific/Auckland", "DE": "Europe/Berlin", "AT": "Europe/Vienna", "CH": "Europe/Zurich", "NL": "Europe/Amsterdam",
              "BE": "Europe/Brussels", "LU": "Europe/Luxembourg", "SE": "Europe/Stockholm", "DK": "Europe/Copenhagen", "NO": "Europe/Oslo",
              "FI": "Europe/Helsinki", "FR": "Europe/Paris", "ES": "Europe/Madrid", "IT": "Europe/Rome", "PT": "Europe/Lisbon",
              "AE": "Asia/Dubai", "SG": "Asia/Singapore", "IL": "Asia/Jerusalem", "JP": "Asia/Tokyo", "KR": "Asia/Seoul", "HK": "Asia/Hong_Kong",
              "QA": "Asia/Qatar", "SA": "Asia/Riyadh"}


def tz_for(country: str, region: str | None = None) -> str:
    if country == "US" and region:
        r = region.lower()
        if r in ("ca", "california", "wa", "washington", "or", "oregon", "nv", "nevada"):
            return "America/Los_Angeles"
        if r in ("tx", "texas", "il", "illinois", "mn", "minnesota", "mo", "missouri", "wi", "wisconsin"):
            return "America/Chicago"
        if r in ("co", "colorado", "az", "arizona", "ut", "utah"):
            return "America/Denver"
    if country == "AU" and region and region.lower() in ("wa", "western australia"):
        return "Australia/Perth"
    return COUNTRY_TZ.get(country, "Europe/London")


def local_send_time(country: str, region: str | None, days_from_now: int, now: datetime | None = None) -> datetime:
    """Next weekday at 08:30-08:59 local time, at least `days_from_now` days ahead. Returned in UTC."""
    tz = ZoneInfo(tz_for(country, region))
    now = (now or datetime.now(ZoneInfo("UTC"))).astimezone(tz)
    target = (now + timedelta(days=days_from_now)).date()
    minute = 30 + (sum(ord(ch) for ch in (country or 'XX')) % 30)  # deterministic 08:30-08:59 local, spread per country
    dt = datetime.combine(target, time(8, minute), tz)
    if days_from_now == 0 and dt <= now:
        if now.time() < time(16, 0):
            dt = now + timedelta(minutes=5)
        else:
            dt = datetime.combine(target + timedelta(days=1), time(8, minute), tz)
    while dt.weekday() >= 5:
        dt += timedelta(days=1)
    return dt.astimezone(ZoneInfo("UTC"))


def local_prices(offer_key: str, currency: str) -> str:
    svc = services_cfg()["services"].get(offer_key, {})
    fx = FX.get(currency, 1.0)

    def conv(v: float) -> str:
        x = v * fx
        step = 50 if x < 5000 else 100 if x < 20000 else 500
        if currency in ("JPY", "KRW"):
            step = 10000
        return f"{int(round(x / step) * step):,}"

    parts = []
    for p in svc.get("packages", []):
        if "setup_gbp" in p:
            parts.append(f"{p['name']}: {currency} {conv(p['setup_gbp'])} setup + {currency} {conv(p['monthly_gbp'])}/month")
        elif "setup_gbp_min" in p:
            s = f"{p['name']}: {currency} {conv(p['setup_gbp_min'])}-{conv(p['setup_gbp_max'])}"
            if "monthly_gbp_min" in p:
                s += f" + {currency} {conv(p['monthly_gbp_min'])}-{conv(p['monthly_gbp_max'])}/month"
            parts.append(s)
        elif "price_gbp" in p:
            parts.append(f"{p['name']}: {currency} {conv(p['price_gbp'])}")
        elif "price_gbp_min" in p:
            parts.append(f"{p['name']}: {currency} {conv(p['price_gbp_min'])}-{conv(p['price_gbp_max'])}")
        elif "monthly_gbp_min" in p:
            parts.append(f"{p['name']}: {currency} {conv(p['monthly_gbp_min'])}-{conv(p['monthly_gbp_max'])}/month")
        elif "monthly_gbp" in p:
            parts.append(f"{p['name']}: {currency} {conv(p['monthly_gbp'])}/month")
    return "; ".join(parts)


def render_html(body: str, footer: str) -> str:
    paras = "".join(f"<p style=\"margin:0 0 14px 0\">{html.escape(p).replace(chr(10), '<br>')}</p>" for p in body.strip().split("\n\n") if p.strip())
    return (
        "<div style=\"font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;line-height:1.5;color:#1f2933;max-width:620px\">"
        f"{paras}<p style=\"margin:28px 0 0 0;font-size:11px;line-height:1.4;color:#8a949e\">{html.escape(footer)}</p></div>"
    )


def pick_contact(contacts: list[dict[str, Any]]) -> dict[str, Any] | None:
    order = {"valid": 0, "catch_all": 1, "unknown": 2, "risky": 3}
    ok = [c for c in contacts if c.get("email") and not c.get("unsubscribed") and c.get("email_status") in order]
    ok.sort(key=lambda c: (0 if c.get("is_decision_maker") else 1, order[c["email_status"]]))
    return ok[0] if ok else None


async def decide_language(company: dict[str, Any], site: dict[str, Any]) -> dict[str, Any]:
    pol = language_policy_for(company["country"], company.get("region"))
    if pol.get("mode") == "en_only":
        return {"language": "en", "mode": "en_only", "formality": "standard business", "native": "en"}
    try:
        res = await get_llm().complete(LANGUAGE_SYSTEM, language_user(company, site, pol), tier="fast", max_tokens=200, temperature=0.0)
        d = res.data or {}
        lang = d.get("language") or pol.get("native", "en")
        mode = d.get("mode") or pol.get("mode", "bilingual")
    except Exception:  # noqa: BLE001
        lang, mode = pol.get("native", "en"), pol.get("mode", "bilingual")
    if mode == "en_only" and pol.get("mode") in ("native_first",):
        mode = "bilingual"  # rule 5: never English-only in native-first markets
    return {"language": lang if mode != "en_only" else "en", "mode": mode, "formality": pol.get("formality", "standard business"), "native": pol.get("native", "en")}


async def write_one(company: dict[str, Any]) -> str:
    contacts = await db.fetch("select * from contacts where company_id=$1", company["id"])
    contact = pick_contact(contacts)
    if not contact:
        await db.set_company_status(company["id"], "rejected", judge_reason="No sendable contact at writing time")
        return "rejected"
    if await db.is_suppressed(contact["email"], company.get("domain")):
        await db.set_company_status(company["id"], "unsubscribed")
        return "suppressed"
    if await db.fetchval("select 1 from sequences where contact_id=$1 and status not in ('stopped','completed')", contact["id"]):
        return "exists"

    site = (company.get("raw") or {}).get("site") or {}
    judge = (company.get("raw") or {}).get("judge") or {}
    judge = {**judge, "pain_points": company.get("pain_points") or [], "why_them": company.get("judge_reason"), "offer": company.get("suggested_offer")}
    lang = await decide_language(company, site)
    offer_key = company.get("suggested_offer") or "automation"
    offer = {"key": offer_key, **{k: v for k, v in services_cfg()["services"].get(offer_key, {}).items() if k in ("name", "pitch", "value_hook")}}
    currency = currency_for(company["country"])
    prices = local_prices(offer_key, currency)
    sender = company_cfg().get("sender", {})

    # free gift: a short audit, in the prospect's language
    hook: dict[str, Any] = {}
    try:
        a = await get_llm().complete(AUDIT_SYSTEM, audit_user(company, site, judge, lang["language"]), tier="smart", max_tokens=1200, temperature=0.3)
        hook = {"type": "audit", **(a.data or {})}
    except Exception as e:  # noqa: BLE001
        log.debug("audit generation failed: %s", e)
    if hook.get("findings") or hook.get("quick_wins"):
        hook_summary = (f"Summary: {hook.get('one_line_summary') or ''} | Findings: {' / '.join(str(x) for x in (hook.get('findings') or [])[:4])} | "
                        f"Quick wins: {' / '.join(str(x) for x in (hook.get('quick_wins') or [])[:3])}")
    else:
        hook_summary = "No audit text available: offer to send a short 5-minute AI opportunity audit of their phone/booking flow if they reply."
    s = get_settings()
    booking = s.calcom_booking_url.strip()

    res = await get_llm().complete(WRITER_SYSTEM, writer_user(company, contact, judge, site, lang, offer, currency, prices, sender, hook_summary, bool(booking)),
                                   schema_hint=WRITER_SCHEMA, tier="smart", max_tokens=2200, temperature=0.5)
    d = res.data or {}
    steps_in = d.get("steps") or []
    if len(steps_in) < 3:
        raise ValueError("writer returned fewer than 3 steps")
    footer = compliance_footer(lang["language"])
    steps = []
    for i, st in enumerate(steps_in[:4]):
        body = (st.get("body") or "").replace("{booking_link}", booking).replace("{audit_link}", "").strip()
        steps.append({"step": i + 1, "send_after_days": int(st.get("send_after_days", [0, 4, 8, 14][i])), "subject": (st.get("subject") or "").strip()[:120],
                      "body_text": body + "\n\n" + footer, "body_html": render_html(body, footer)})
    status = "pending_review" if await review_mode() else "approved"
    first_at = local_send_time(company["country"], company.get("region"), 0)
    await db.execute(
        """insert into sequences(contact_id, company_id, offer, language, language_mode, status, current_step, next_send_at, steps, hook_asset)
           values($1,$2,$3,$4,$5,$6,0,$7,$8,$9)""",
        contact["id"], company["id"], offer_key, lang["language"], lang["mode"], status, first_at, steps, hook or None)
    await db.log_event("company", company["id"], "sequence_written", {"language": lang["language"], "mode": lang["mode"], "provider": res.provider, "status": status})
    return status


async def run(batch: int = BATCH) -> dict[str, Any]:
    if await db.get_setting("paused", False):
        return {"paused": True}
    rows = await db.fetch(
        """select c.* from companies c where c.status='qualified'
             and not exists (select 1 from sequences s where s.company_id=c.id and s.status not in ('stopped','completed'))
           order by c.judge_score desc nulls last, c.signal_strength desc limit $1""", batch)
    sem = asyncio.Semaphore(CONCURRENCY)
    out: dict[str, Any] = {"processed": 0, "approved": 0, "pending_review": 0, "rejected": 0, "exists": 0, "suppressed": 0, "errors": 0}

    async def one(c: dict[str, Any]) -> None:
        async with sem:
            try:
                out[await write_one(c)] += 1
            except Exception as e:  # noqa: BLE001
                out["errors"] += 1
                log.warning("writer failed %s: %s", c.get("name"), e)
            out["processed"] += 1

    await asyncio.gather(*(one(c) for c in rows))
    return out
