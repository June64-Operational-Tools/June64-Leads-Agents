"""Closer's Assistant: post-call note -> deal -> proposal + contract + payment link -> follow-ups -> paid -> handover."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from .. import db
from ..config import company_cfg, compliance_footer, currency_for, get_settings, services_cfg
from ..llm.prompts import COVER_NOTE_SYSTEM, FOLLOWUP_SYSTEM, NOTE_PARSER_SYSTEM, cover_note_user, followup_user, note_parser_user
from ..llm.router import get_llm
from .writer import FX, render_html

log = logging.getLogger("agents.closer")


def _to_gbp(value: float, currency: str) -> float:
    return float(value) / FX.get(currency, 1.0)


async def on_meeting_note(meeting_id: Any, note: str, by: str = "telegram") -> dict[str, Any]:
    """The human's 2-line note after a call. Creates the deal and (if allowed) sends the proposal straight away."""
    m = await db.fetchrow("select * from meetings where id=$1", meeting_id)
    if not m:
        raise ValueError("meeting not found")
    company = await db.fetchrow("select * from companies where id=$1", m["company_id"]) or {}
    contact = await db.fetchrow("select * from contacts where id=$1", m["contact_id"]) or {}
    await db.execute("update meetings set outcome_note=$2, status='completed' where id=$1", meeting_id, note)
    low = note.lower().strip()
    if low.startswith(("lost", "no deal", "not a fit", "no-show", "no show", "dead")):
        await db.set_company_status(company["id"], "lost")
        await db.execute("update meetings set status=$2 where id=$1", meeting_id, "no_show" if "show" in low else "completed")
        return {"lost": True}

    currency = currency_for(company.get("country", "GB"))
    res = await get_llm().complete(NOTE_PARSER_SYSTEM, note_parser_user(note, company, currency), tier="smart", max_tokens=900, temperature=0.1)
    d = res.data or {}
    service = d.get("service") if d.get("service") in services_cfg()["services"] else (company.get("suggested_offer") or "automation")
    value = Decimal(str(d.get("value") or 0))
    monthly = Decimal(str(d.get("monthly") or 0))
    cur = (d.get("currency") or currency).upper()
    adv_pct = int(d.get("advance_pct") or (100 if service == "audit" else 50))
    disc = int(d.get("discount_pct") or 0)
    advance = (value * adv_pct / 100) if value > 0 else monthly  # retainers: first month in advance
    advance = advance.quantize(Decimal("0.01"))
    go_live = None
    if d.get("go_live_target"):
        try:
            go_live = date.fromisoformat(str(d["go_live_target"])[:10])
        except ValueError:
            go_live = None
    deal_id = await db.fetchval(
        """insert into deals(company_id, contact_id, meeting_id, service, title, scope, value, monthly, currency, advance_pct, advance_amount,
                             discount_pct, stage, go_live_target, human_note)
           values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,'proposal_draft',$13,$14) returning id""",
        company.get("id"), contact.get("id"), meeting_id, service, (d.get("title") or f"{services_cfg()['services'][service]['name']} for {company.get('name')}")[:200],
        d.get("scope"), value, monthly, cur, adv_pct, advance, disc, go_live, note)
    await db.execute("update deals set stripe_payment_link=null where id=$1", deal_id)
    await db.execute("update companies set status='proposal', raw = raw || jsonb_build_object('deal_plan', $2::jsonb) where id=$1", company["id"],
                     {k: d.get(k) for k in ("package", "deliverables", "timeline", "language", "notes")})
    await db.bump("proposals")
    threshold = float(await db.get_setting("proposal_approval_threshold_gbp", 10000))
    total_gbp = _to_gbp(float(value) + 12 * float(monthly), cur)
    allowed_disc = int(services_cfg()["terms"].get("escalate_discount_above_pct", 10))
    if total_gbp > threshold or disc > allowed_disc:
        await db.execute("update deals set stage='awaiting_approval' where id=$1", deal_id)
        tid = await db.create_task("proposal_approval", f"Approve proposal: {company.get('name')} ({cur} {value:,.0f} + {cur} {monthly:,.0f}/mo)",
                                   {"deal_id": str(deal_id), "value": float(value), "monthly": float(monthly), "currency": cur, "discount_pct": disc},
                                   [{"key": "approve", "label": "Approve & send"}, {"key": "reject", "label": "Hold"}])
        from ..services import telegram
        mid = await telegram.send_message(
            f"🧾 <b>Proposal needs approval</b> — {telegram.html_escape(company.get('name',''))}\n{cur} {value:,.0f} one-off + {cur} {monthly:,.0f}/month, "
            f"advance {adv_pct}% = {cur} {advance:,.0f}" + (f", discount {disc}%" if disc else ""),
            buttons=[[("✅ Approve & send", f"t:{tid}:approve"), ("⏸ Hold", f"t:{tid}:reject")]])
        if mid:
            await db.execute("update tasks set telegram_message_id=$2 where id=$1", tid, mid)
        return {"deal_id": str(deal_id), "awaiting_approval": True}
    await send_proposal(deal_id)
    return {"deal_id": str(deal_id), "sent": True}


async def send_proposal(deal_id: Any) -> dict[str, Any]:
    from ..services import pdf, resend_client, storage, stripe_client, telegram
    s = get_settings()
    deal = await db.fetchrow("select * from deals where id=$1", deal_id)
    company = await db.fetchrow("select * from companies where id=$1", deal["company_id"]) or {}
    contact = await db.fetchrow("select * from contacts where id=$1", deal["contact_id"]) or {}
    plan = (company.get("raw") or {}).get("deal_plan") or {}
    lang = plan.get("language") or company.get("language") or "en"
    service = services_cfg()["services"].get(deal["service"], {"name": deal["service"]})
    sender = company_cfg().get("sender", {})

    # payment link first (so the cover note can reference it)
    pay_url, pay_id = deal.get("stripe_payment_link"), deal.get("stripe_payment_link_id")
    if not pay_url:
        amount = Decimal(str(deal["advance_amount"] or 0))
        if amount > 0:
            pay_url, pay_id = await stripe_client.create_payment_link(
                amount=amount, currency=deal["currency"], name=f"June64 — {deal['title']} (advance)",
                description=f"{deal['advance_pct']}% advance for {deal['title']}", metadata={"deal_id": str(deal_id), "company": company.get("name", "")},
                after_url=f"{s.public_base_url}/paid?deal={deal_id}")
    cover: dict[str, Any] = {}
    try:
        res = await get_llm().complete(COVER_NOTE_SYSTEM, cover_note_user({**deal, "advance_amount": float(deal["advance_amount"] or 0)}, company, contact, lang, sender, pay_url or ""),
                                       tier="smart", max_tokens=500, temperature=0.4)
        cover = res.data or {}
    except Exception as e:  # noqa: BLE001
        log.warning("cover note failed: %s", e)
    deal_for_pdf = {**deal, "deliverables": plan.get("deliverables") or [], "timeline": plan.get("timeline") or [], "situation": deal.get("scope")}
    prop = pdf.build_proposal_pdf(deal=deal_for_pdf, company=company, contact=contact, service=service, language=lang, cover_note=cover.get("body") if lang != "en" else None)
    contract = pdf.build_contract_pdf(deal=deal_for_pdf, company=company, contact=contact, language="en")
    prop_url = await storage.save_bytes(prop, f"proposal-{company.get('domain') or 'client'}.pdf")
    contract_url = await storage.save_bytes(contract, f"agreement-{company.get('domain') or 'client'}.pdf")

    subject = cover.get("subject") or f"June64 proposal: {deal['title']}"
    body = (cover.get("body") or f"Hi {contact.get('first_name') or ''},\n\nThank you for the call. Attached are the proposal and the agreement for {deal['title']}. "
            f"The next step is the {deal['advance_pct']}% advance via the secure link below; work starts as soon as it clears.\n\n{sender.get('name')}")
    links = f"\n\nProposal: {prop_url}\nAgreement: {contract_url}" + (f"\nSecure payment ({deal['currency']} {float(deal['advance_amount'] or 0):,.0f}): {pay_url}" if pay_url else "")
    text = body + links
    footer = compliance_footer("en")
    from_email = s.resend_from_email or f"hello@{s.resend_from_domain}"
    sent = await resend_client.send_email(to=contact["email"], subject=subject, html=render_html(text, footer), text=text + "\n\n" + footer,
                                          from_email=from_email, from_name=s.resend_from_name, reply_to=s.resend_reply_to, tags={"kind": "proposal"})
    await db.execute("insert into messages(contact_id, company_id, direction, from_email, to_email, subject, body_text, provider, provider_message_id, thread_key, status, sent_at, meta) "
                     "values($1,$2,'out',$3,$4,$5,$6,$7,$8,$9,'sent',now(),$10)",
                     contact["id"], company["id"], from_email, contact["email"], subject, text, sent.provider, sent.id, str(contact["id"]), {"kind": "proposal", "deal_id": str(deal_id)})
    await db.execute("""update deals set stage='proposal_sent', proposal_pdf_path=$2, contract_pdf_path=$3, stripe_payment_link=$4, stripe_payment_link_id=$5,
                        sent_at=now(), last_followup_at=now() where id=$1""", deal_id, prop_url, contract_url, pay_url, pay_id)
    await telegram.send_message(f"📨 Proposal sent to {telegram.html_escape(company.get('name',''))}: {deal['currency']} {float(deal['value']):,.0f}"
                                f" + {deal['currency']} {float(deal['monthly']):,.0f}/mo · advance {deal['currency']} {float(deal['advance_amount'] or 0):,.0f}\n{prop_url}")
    await db.log_event("deal", deal_id, "proposal_sent", {"pay_id": pay_id})
    return {"proposal": prop_url, "contract": contract_url, "payment": pay_url}


async def followups() -> dict[str, Any]:
    """Day 2 / 4 / 7 reminders for unsigned or unpaid proposals, then escalate to a human."""
    from ..services import resend_client, telegram
    s = get_settings()
    rows = await db.fetch(
        """select d.*, c.name company_name, c.language, ct.email, ct.full_name, ct.first_name from deals d
           join companies c on c.id=d.company_id join contacts ct on ct.id=d.contact_id
           where d.stage in ('proposal_sent','contract_sent','signed') and d.paid_at is null and d.sent_at is not null""")
    out = {"followups": 0, "escalated": 0}
    now = datetime.now(timezone.utc)
    for d in rows:
        age = (now - d["sent_at"]).days
        n = d["followup_count"]
        due = (n == 0 and age >= 2) or (n == 1 and age >= 4) or (n == 2 and age >= 7)
        if n >= 3 and age >= 7:
            if not await db.fetchval("select 1 from tasks where type='unpaid' and status='open' and payload->>'deal_id'=$1", str(d["id"])):
                tid = await db.create_task("unpaid", f"No signature/payment after 7 days: {d['company_name']}", {"deal_id": str(d["id"])},
                                           [{"key": "chase", "label": "Keep chasing"}, {"key": "call", "label": "I will call"}, {"key": "close", "label": "Close as lost"}])
                mid = await telegram.send_message(f"⏳ <b>{telegram.html_escape(d['company_name'])}</b>: proposal sent {age} days ago, 3 reminders, no payment yet.",
                                                  buttons=[[("Keep chasing", f"t:{tid}:chase"), ("I'll call", f"t:{tid}:call"), ("Close", f"t:{tid}:close")]])
                if mid:
                    await db.execute("update tasks set telegram_message_id=$2 where id=$1", tid, mid)
                out["escalated"] += 1
            continue
        if not due:
            continue
        lang = d.get("language") or "en"
        try:
            res = await get_llm().complete(FOLLOWUP_SYSTEM, followup_user(d, {"name": d["company_name"]}, {"full_name": d["full_name"]}, lang, n + 1, d.get("stripe_payment_link") or ""),
                                           tier="fast", max_tokens=300, temperature=0.4)
            f = res.data or {}
        except Exception:  # noqa: BLE001
            f = {}
        subject = f.get("subject") or f"Re: June64 proposal: {d['title']}"
        body = f.get("body") or f"Hi {d.get('first_name') or ''}, just checking you received the proposal for {d['title']}. Happy to answer any questions. {company_cfg()['sender']['name']}"
        if d.get("stripe_payment_link") and d["stripe_payment_link"] not in body:
            body += f"\n\nSecure payment link: {d['stripe_payment_link']}"
        footer = compliance_footer(lang)
        from_email = s.resend_from_email or f"hello@{s.resend_from_domain}"
        sent = await resend_client.send_email(to=d["email"], subject=subject, html=render_html(body, footer), text=body + "\n\n" + footer,
                                              from_email=from_email, from_name=s.resend_from_name, reply_to=s.resend_reply_to, tags={"kind": "proposal_followup"})
        await db.execute("insert into messages(contact_id, company_id, direction, from_email, to_email, subject, body_text, provider, provider_message_id, thread_key, status, sent_at, meta) "
                         "values($1,$2,'out',$3,$4,$5,$6,$7,$8,$9,'sent',now(),$10)",
                         d["contact_id"], d["company_id"], from_email, d["email"], subject, body, sent.provider, sent.id, str(d["contact_id"]), {"kind": "proposal_followup", "n": n + 1})
        await db.execute("update deals set followup_count=followup_count+1, last_followup_at=now() where id=$1", d["id"])
        out["followups"] += 1
    return out


async def on_payment(ev: dict[str, Any]) -> dict[str, Any]:
    """Stripe payment event (already verified + parsed)."""
    from ..services import resend_client, telegram
    deal_id = (ev.get("metadata") or {}).get("deal_id")
    if await db.fetchval("select 1 from payments where stripe_event_id=$1", ev.get("event_id")):
        return {"duplicate": True}
    await db.execute("insert into payments(deal_id, stripe_event_id, stripe_object_id, amount, currency, status, raw) values($1,$2,$3,$4,$5,'succeeded',$6)",
                     deal_id, ev.get("event_id"), ev.get("object_id"), Decimal(str(ev.get("amount") or 0)), (ev.get("currency") or "").upper(), ev)
    if not deal_id:
        await telegram.send_message(f"💷 Payment received {ev.get('currency','').upper()} {float(ev.get('amount') or 0):,.2f} (no deal matched)")
        return {"unmatched": True}
    deal = await db.fetchrow("select * from deals where id=$1", deal_id)
    company = await db.fetchrow("select * from companies where id=$1", deal["company_id"]) or {}
    contact = await db.fetchrow("select * from contacts where id=$1", deal["contact_id"]) or {}
    await db.execute("update deals set stage='advance_paid', paid_at=now() where id=$1", deal_id)
    await db.set_company_status(company["id"], "customer")
    await db.bump("deals_won")
    await db.execute("select bump_metric(current_date, 'revenue', 0)")  # ensure row
    await db.execute("update metrics_daily set revenue = revenue + $1 where day=current_date", Decimal(str(ev.get("amount") or 0)))
    await telegram.send_message(f"🎉 <b>DEAL CLOSED — advance received</b>\n{telegram.html_escape(company.get('name',''))} paid {ev.get('currency','').upper()} "
                                f"{float(ev.get('amount') or 0):,.2f} for {telegram.html_escape(deal['title'])}.\nHandover brief is in the dashboard.")
    # welcome + handover
    s = get_settings()
    sender = company_cfg().get("sender", {})
    body = (f"Hi {contact.get('first_name') or ''},\n\nThank you — your advance for {deal['title']} has been received and the project is now live on our side.\n\n"
            f"Next steps:\n1. We'll send a short kick-off questionnaire within 24 hours.\n2. Kick-off call this week to confirm scope and access.\n"
            f"3. First milestone update within 7 days.\n\nYou can reply to this email at any time.\n\n{sender.get('name')}\n{sender.get('title')}")
    footer = compliance_footer("en")
    try:
        await resend_client.send_email(to=contact["email"], subject=f"Welcome aboard — {deal['title']}", html=render_html(body, footer), text=body + "\n\n" + footer,
                                       from_email=s.resend_from_email or f"hello@{s.resend_from_domain}", from_name=s.resend_from_name, reply_to=s.resend_reply_to, tags={"kind": "welcome"})
    except Exception as e:  # noqa: BLE001
        log.warning("welcome email failed: %s", e)
    await db.create_task("info", f"Handover: {company.get('name')} — {deal['title']}",
                         {"deal_id": str(deal_id), "scope": deal.get("scope"), "go_live_target": str(deal.get("go_live_target")), "human_note": deal.get("human_note"),
                          "contact": contact.get("email")}, [{"key": "ack", "label": "Picked up by delivery"}])
    await db.execute("update deals set stage='handed_over' where id=$1 and stage='advance_paid'", deal_id)
    await db.log_event("deal", deal_id, "advance_paid", {"amount": ev.get("amount")})
    return {"deal_id": str(deal_id), "paid": True}


async def request_referrals() -> dict[str, Any]:
    """30 days after advance: ask delivered clients for a review + two intros (once)."""
    from ..services import resend_client
    s = get_settings()
    rows = await db.fetch(
        """select d.*, ct.email, ct.first_name, c.name company_name from deals d join contacts ct on ct.id=d.contact_id join companies c on c.id=d.company_id
           where d.stage='handed_over' and d.paid_at < now() - interval '30 days'
             and not exists (select 1 from events e where e.entity_type='deal' and e.entity_id=d.id and e.event='referral_asked')""")
    n = 0
    for d in rows:
        body = (f"Hi {d.get('first_name') or ''},\n\nIt has been a month since we started on {d['title']} — I hope it is already saving you time.\n\n"
                f"Two small asks: if you are happy with the work, a short Google review would mean a lot. And if you know one or two business owners who "
                f"struggle with the same problem you had, I would be grateful for an introduction.\n\nThank you,\n{company_cfg()['sender']['name']}")
        footer = compliance_footer("en")
        await resend_client.send_email(to=d["email"], subject=f"One month in — a quick favour", html=render_html(body, footer), text=body + "\n\n" + footer,
                                       from_email=s.resend_from_email or f"hello@{s.resend_from_domain}", from_name=s.resend_from_name, reply_to=s.resend_reply_to, tags={"kind": "referral"})
        await db.log_event("deal", d["id"], "referral_asked", {})
        n += 1
    return {"referral_requests": n}


async def run() -> dict[str, Any]:
    out = await followups()
    out.update(await request_referrals())
    return out
