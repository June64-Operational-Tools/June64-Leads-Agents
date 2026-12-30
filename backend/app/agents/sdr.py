"""SDR: reads replies, classifies, answers, books calls, escalates; also handles delivery events and bookings."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .. import db
from ..config import company_cfg, currency_for, get_settings, services_cfg
from ..llm.prompts import BRIEF_SYSTEM, SDR_SCHEMA, SDR_SYSTEM, brief_user, sdr_user
from ..llm.router import get_llm
from .writer import local_prices, render_html, tz_for

log = logging.getLogger("agents.sdr")

AUTO_REPLY_RE = re.compile(r"(automatic reply|auto[- ]?reply|out of (the )?office|abwesenheit|abwesend|absence du bureau|fuori sede|fuera de la oficina|"
                           r"afwezig|on leave|on holiday|on vacation|annual leave|autosvar|automatisk svar)", re.I)
BOUNCE_RE = re.compile(r"(undeliverable|delivery (status|failure)|mail delivery failed|returned mail|delivery has failed|mailer-daemon|postmaster|"
                       r"address not found|user unknown|unzustellbar|non remis|no se pudo entregar)", re.I)
UNSUB_RE = re.compile(r"\b(unsubscribe|remove me|stop emailing|stop contacting|take me off|opt[- ]?out|abbestellen|désabonner|desuscribir|"
                      r"cancellami|uitschrijven|no more emails|do not contact)\b", re.I)

ESCALATE_KEYWORDS = re.compile(r"(lawyer|solicitor|legal|gdpr|dpa|data protection|complain|complaint|spam|report you|harass|reference|testimonial|"
                               r"speak to (your )?(ceo|founder|owner|director)|discount|cheaper|anwalt|datenschutz|avocat|rgpd)", re.I)


# ------------------------------------------------------------------ inbound intake

async def intake(inbound: Any) -> str | None:
    """Store an inbound email and return the message id, or None if it is not for us / duplicate."""
    from_email = (getattr(inbound, "from_email", None) or "").lower().strip()
    if not from_email:
        return None
    if inbound.message_id and await db.fetchval("select 1 from messages where provider_message_id=$1 and direction='in'", inbound.message_id):
        return None
    contact = await db.fetchrow("select * from contacts where lower(email)=$1", from_email)
    if not contact:
        # maybe a colleague replied from the same domain, or a forwarded thread: match by domain
        dom = from_email.split("@")[-1]
        comp = await db.fetchrow("select id from companies where domain=$1", dom)
        if comp:
            cid = await db.upsert_contact(comp["id"], {"email": from_email, "full_name": getattr(inbound, "from_name", None), "email_status": "valid", "email_source": "reply"})
            contact = await db.fetchrow("select * from contacts where id=$1", cid)
    if not contact:
        if BOUNCE_RE.search(getattr(inbound, "subject", "") or "") or from_email.startswith(("mailer-daemon", "postmaster")):
            await _handle_bounce_report(inbound)
        else:
            log.info("inbound from unknown sender %s ignored", from_email)
        return None
    seq = await db.fetchrow("select id from sequences where contact_id=$1 order by created_at desc limit 1", contact["id"])
    mid = await db.fetchval(
        """insert into messages(sequence_id, contact_id, company_id, direction, from_email, to_email, subject, body_text, body_html, provider,
                                provider_message_id, in_reply_to, thread_key, status, received_at, meta)
           values($1,$2,$3,'in',$4,$5,$6,$7,$8,'resend',$9,$10,$11,'received',$12,$13) returning id""",
        seq["id"] if seq else None, contact["id"], contact["company_id"], from_email, getattr(inbound, "to", None), getattr(inbound, "subject", None),
        getattr(inbound, "text", None), getattr(inbound, "html", None), getattr(inbound, "message_id", None), getattr(inbound, "in_reply_to", None),
        str(contact["id"]), getattr(inbound, "received_at", None) or datetime.now(timezone.utc),
        {"references": getattr(inbound, "references", []), **({"resend_receiving_id": inbound.raw.get("resend_receiving_id")} if getattr(inbound, "raw", None) and inbound.raw.get("resend_receiving_id") else {})})
    await db.bump("replies")
    return str(mid)


async def _handle_bounce_report(inbound: Any) -> None:
    from ..utils.text import find_emails
    for e in find_emails((getattr(inbound, "text", "") or "") + " " + (getattr(inbound, "html", "") or "")):
        c = await db.fetchrow("select id, company_id from contacts where lower(email)=$1", e)
        if c:
            await db.suppress(e, "bounce")
            await db.execute("update contacts set email_status='invalid' where id=$1", c["id"])
            await db.execute("update sequences set status='stopped' where contact_id=$1 and status in ('approved','active','pending_review')", c["id"])
            await db.bump("bounced")


# ------------------------------------------------------------------ delivery events (Resend webhooks)

async def on_delivery_event(event_type: str, data: dict[str, Any]) -> None:
    pid = data.get("email_id") or data.get("id")
    to = (data.get("to") or [None])[0] if isinstance(data.get("to"), list) else data.get("to")
    status_map = {"email.delivered": "delivered", "email.bounced": "bounced", "email.complained": "complained", "email.opened": "opened", "email.clicked": "clicked"}
    st = status_map.get(event_type)
    if not st:
        return
    if pid:
        # never downgrade delivered->opened ordering issues; just record the latest meaningful state
        await db.execute("update messages set status=$2, meta = meta || $3 where provider_message_id=$1", pid, st, {"last_event": event_type})
    if event_type == "email.delivered":
        await db.bump("delivered")
    if event_type in ("email.bounced", "email.complained") and to:
        c = await db.fetchrow("select id, company_id from contacts where lower(email)=$1", to.lower())
        comp = await db.fetchrow("select domain from companies where id=$1", c["company_id"]) if c else None
        await db.suppress(to, "bounce" if event_type == "email.bounced" else "complaint", comp["domain"] if comp else None)
        if c:
            await db.execute("update contacts set email_status='invalid' where id=$1", c["id"])
            await db.execute("update sequences set status='stopped' where contact_id=$1 and status in ('approved','active','pending_review')", c["id"])
        await db.bump("bounced" if event_type == "email.bounced" else "unsubscribes")


# ------------------------------------------------------------------ reply handling

async def _slots_for(contact: dict[str, Any], company: dict[str, Any]) -> tuple[list[str], str]:
    from ..services import calcom
    tz = tz_for(company["country"], company.get("region"))
    try:
        now = datetime.now(timezone.utc)
        slots = await calcom.available_slots(now + timedelta(hours=20), now + timedelta(days=6), tz)
    except Exception:  # noqa: BLE001
        slots = []
    # pick up to 3 spread across days, within 09:00-18:00 local
    out: list[str] = []
    seen_days: set[str] = set()
    for dt in slots:
        loc = dt.astimezone(ZoneInfo(tz))
        if loc.hour < 9 or loc.hour >= 18 or loc.weekday() >= 5:
            continue
        d = loc.strftime("%Y-%m-%d")
        if d in seen_days:
            continue
        seen_days.add(d)
        out.append(loc.strftime("%a %d %b, %H:%M"))
        if len(out) == 3:
            break
    return out, tz


async def handle_reply(message_id: str) -> dict[str, Any]:
    """Classify + act on one inbound message. Idempotent: skips if already classified."""
    msg = await db.fetchrow("select * from messages where id=$1", message_id)
    if not msg or msg["classification"]:
        return {"skipped": True}
    contact = await db.fetchrow("select * from contacts where id=$1", msg["contact_id"])
    company = await db.fetchrow("select * from companies where id=$1", msg["company_id"])
    subject, body = msg.get("subject") or "", msg.get("body_text") or ""
    from ..services.resend_client import strip_quoted_reply
    body_clean = strip_quoted_reply(body)[:4000]

    # deterministic classes first
    if BOUNCE_RE.search(subject) or BOUNCE_RE.search(body_clean[:400]):
        await _classify(msg, "bounce", 0.99, "wait", False)
        await db.suppress(contact["email"], "bounce", company.get("domain"))
        await db.execute("update sequences set status='stopped' where contact_id=$1", contact["id"])
        await db.bump("bounced")
        return {"classification": "bounce"}
    if AUTO_REPLY_RE.search(subject) or AUTO_REPLY_RE.search(body_clean[:300]):
        await _classify(msg, "ooo", 0.95, "wait", False)
        await db.execute("update sequences set next_send_at = greatest(next_send_at, now() + interval '5 days'), status = case when status='replied' then 'active' else status end where contact_id=$1 and status in ('active','approved','replied')", contact["id"])
        return {"classification": "ooo"}
    if UNSUB_RE.search(body_clean) and len(body_clean) < 400:
        await _classify(msg, "unsubscribe", 0.95, "unsubscribe", False)
        await _unsubscribe(contact, company)
        return {"classification": "unsubscribe"}

    thread = await db.fetch("select direction, subject, body_text, sent_at, received_at from messages where contact_id=$1 order by created_at asc", contact["id"])
    thread[-1] = {**thread[-1], "body_text": body_clean}
    offer_key = company.get("suggested_offer") or "automation"
    offer = {"key": offer_key, **{k: v for k, v in services_cfg()["services"].get(offer_key, {}).items() if k in ("name", "pitch")}}
    currency = currency_for(company["country"])
    slots, tz = await _slots_for(contact, company)
    res = await get_llm().complete(SDR_SYSTEM, sdr_user(thread, company, contact, offer, local_prices(offer_key, currency), currency, slots, tz),
                                   schema_hint=SDR_SCHEMA, tier="smart", max_tokens=900, temperature=0.4)
    d = res.data or {}
    cls = d.get("classification") or "other"
    conf = float(d.get("confidence") or 0.5)
    action = d.get("action") or "escalate"
    needs_human = bool(d.get("needs_human")) or conf < 0.6 or bool(ESCALATE_KEYWORDS.search(body_clean))
    reply_subject = d.get("reply_subject") or (subject if subject.lower().startswith("re:") else f"Re: {subject}")
    reply_body = (d.get("reply_body") or "").replace("{booking_link}", get_settings().calcom_booking_url or "").strip()
    await _classify(msg, cls, conf, action, needs_human, ai_draft=reply_body, language=d.get("language"), summary=d.get("summary_for_human"), qual=d.get("qualification"))

    # company status + sequence
    await db.execute("update sequences set status='replied' where contact_id=$1 and status in ('approved','active','pending_review')", contact["id"])
    if cls in ("interested", "question", "objection", "referral"):
        await db.bump("positive") if cls == "interested" else None
        if company["status"] not in ("booked", "proposal", "customer"):
            await db.set_company_status(company["id"], "replied")
    elif cls == "not_now":
        days = int(await db.get_setting("recontact_after_days", 60))
        await db.set_company_status(company["id"], "later", recontact_at=datetime.now(timezone.utc) + timedelta(days=days))
    elif cls == "not_interested":
        await db.set_company_status(company["id"], "lost")
    elif cls == "unsubscribe":
        await _unsubscribe(contact, company)
        return {"classification": cls}

    if needs_human or action == "escalate":
        await _escalate(msg, contact, company, cls, d)
        return {"classification": cls, "escalated": True}
    if action in ("reply_and_offer_call", "reply_only", "book_later") and reply_body:
        await send_reply(msg["id"], reply_body, subject=reply_subject, by="agent")
    return {"classification": cls, "action": action}


async def _classify(msg: dict[str, Any], cls: str, conf: float, action: str, needs_human: bool, *, ai_draft: str | None = None,
                    language: str | None = None, summary: str | None = None, qual: dict | None = None) -> None:
    await db.execute(
        "update messages set classification=$2, classification_conf=$3, needs_human=$4, ai_draft=$5, language=coalesce($6, language), "
        "meta = meta || $7 where id=$1",
        msg["id"], cls, conf, needs_human, ai_draft, language, {"action": action, "summary": summary, "qualification": qual})


async def _unsubscribe(contact: dict[str, Any], company: dict[str, Any]) -> None:
    await db.suppress(contact["email"], "unsubscribe", company.get("domain"))
    await db.execute("update sequences set status='stopped' where contact_id=$1", contact["id"])
    await db.set_company_status(company["id"], "unsubscribed")
    await db.bump("unsubscribes")


async def _escalate(msg: dict[str, Any], contact: dict[str, Any], company: dict[str, Any], cls: str, d: dict[str, Any]) -> None:
    from ..services import telegram
    draft = (d.get("reply_body") or "").strip()
    tid = await db.create_task("escalation", f"Reply needs you: {company['name']} ({cls})",
                               {"message_id": str(msg["id"]), "company_id": str(company["id"]), "contact": contact.get("full_name") or contact.get("email"),
                                "classification": cls, "reason": d.get("escalation_reason"), "summary": d.get("summary_for_human"), "draft": draft},
                               [{"key": "send_draft", "label": "Send AI draft"}, {"key": "ignore", "label": "Ignore"}, {"key": "mark_lost", "label": "Close as lost"}])
    body = (msg.get("body_text") or "")[:700]
    text = (f"🙋 <b>Reply needs you</b> — {telegram.html_escape(company['name'])} ({company['country']})\n"
            f"<b>From:</b> {telegram.html_escape(contact.get('full_name') or contact['email'])}\n"
            f"<b>Class:</b> {cls} · <b>Why:</b> {telegram.html_escape(str(d.get('escalation_reason') or d.get('summary_for_human') or ''))}\n\n"
            f"<b>They wrote:</b>\n<i>{telegram.html_escape(body)}</i>\n\n"
            + (f"<b>AI draft:</b>\n{telegram.html_escape(draft[:900])}\n\n" if draft else "")
            + "Open Inbox in the dashboard to send your own reply instead.")
    buttons = [[("✅ Send draft", f"t:{tid}:send_draft")] if draft else []] + [[("🙈 Ignore", f"t:{tid}:ignore"), ("❌ Lost", f"t:{tid}:mark_lost")]]
    buttons = [b for b in buttons if b]
    mid = await telegram.send_message(text, buttons=buttons)
    if mid:
        await db.execute("update tasks set telegram_message_id=$2 where id=$1", tid, mid)


async def send_reply(inbound_message_id: str, body: str, *, subject: str | None = None, by: str = "agent") -> str | None:
    """Send a reply in an existing thread (agent or human-authored)."""
    from ..services import resend_client
    from ..config import compliance_footer
    msg = await db.fetchrow("select * from messages where id=$1", inbound_message_id)
    contact = await db.fetchrow("select * from contacts where id=$1", msg["contact_id"])
    company = await db.fetchrow("select * from companies where id=$1", msg["company_id"])
    s = get_settings()
    subject = subject or (msg["subject"] if (msg["subject"] or "").lower().startswith("re:") else f"Re: {msg['subject']}")
    footer = compliance_footer(msg.get("language") or "en")
    from_email = s.resend_from_email or f"hello@{s.resend_from_domain}"
    res = await resend_client.send_email(to=contact["email"], subject=subject, html=render_html(body, footer), text=body + "\n\n" + footer,
                                         from_email=from_email, from_name=s.resend_from_name, reply_to=s.resend_reply_to,
                                         in_reply_to=msg.get("provider_message_id"), references=(msg.get("meta") or {}).get("references") or [],
                                         tags={"kind": "reply", "by": by})
    mid = await db.fetchval(
        """insert into messages(sequence_id, contact_id, company_id, direction, from_email, to_email, subject, body_text, body_html, provider,
                                provider_message_id, in_reply_to, thread_key, status, language, sent_at, meta)
           values($1,$2,$3,'out',$4,$5,$6,$7,$8,$9,$10,$11,$12,'sent',$13,now(),$14) returning id""",
        msg.get("sequence_id"), contact["id"], company["id"], from_email, contact["email"], subject, body, render_html(body, footer), res.provider, res.id,
        msg.get("provider_message_id"), str(contact["id"]), msg.get("language"), {"by": by})
    await db.execute("update messages set needs_human=false where id=$1", inbound_message_id)
    await db.log_event("company", company["id"], "reply_sent", {"by": by})
    return str(mid)


# ------------------------------------------------------------------ bookings (Cal.com webhook)

async def on_booking(event: str, b: Any) -> dict[str, Any]:
    from ..services import telegram
    email = (getattr(b, "attendee_email", "") or "").lower()
    contact = await db.fetchrow("select * from contacts where lower(email)=$1", email) if email else None
    company = await db.fetchrow("select * from companies where id=$1", contact["company_id"]) if contact else None
    if event in ("BOOKING_CANCELLED",):
        await db.execute("update meetings set status='cancelled' where calcom_uid=$1", b.uid)
        if company:
            await db.set_company_status(company["id"], "replied")
        await telegram.send_message(f"📅 Booking cancelled: {telegram.html_escape(getattr(b, 'attendee_name', '') or email)}")
        return {"cancelled": True}
    if event == "MEETING_ENDED":
        await db.execute("update meetings set status='completed' where calcom_uid=$1 and status='scheduled'", b.uid)
        return {"ended": True}
    existing = await db.fetchrow("select id from meetings where calcom_uid=$1", b.uid)
    if existing and event == "BOOKING_RESCHEDULED":
        await db.execute("update meetings set start_at=$2, end_at=$3, status='rescheduled' where id=$1", existing["id"], b.start, b.end)
        await telegram.send_message(f"📅 Rescheduled: {telegram.html_escape(getattr(b, 'attendee_name', '') or email)} → {b.start:%a %d %b %H:%M} ({b.timezone})")
        return {"rescheduled": True}
    if existing:
        return {"duplicate": True}
    mid = await db.fetchval(
        """insert into meetings(contact_id, company_id, calcom_booking_id, calcom_uid, start_at, end_at, timezone, join_url, attendee_email, attendee_name, status)
           values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'scheduled') returning id""",
        contact["id"] if contact else None, company["id"] if company else None, str(getattr(b, "booking_id", "") or ""), b.uid, b.start, b.end,
        b.timezone, b.join_url, email, getattr(b, "attendee_name", None))
    await db.bump("meetings")
    if company:
        await db.set_company_status(company["id"], "booked")
        await db.execute("update sequences set status='stopped' where company_id=$1 and status in ('approved','active','pending_review','replied')", company["id"])
        if company.get("search_plan_id"):
            await db.execute("update search_plans set booked_total=booked_total+1 where id=$1", company["search_plan_id"])
    brief = await build_brief(mid)
    tg = await telegram.send_message(brief["telegram"], buttons=[[("Open dashboard", f"url:{get_settings().public_base_url}")]] if False else None)
    if tg:
        await db.execute("update meetings set telegram_message_id=$2 where id=$1", mid, tg)
    return {"meeting_id": str(mid)}


async def build_brief(meeting_id: Any) -> dict[str, Any]:
    from ..services import telegram
    m = await db.fetchrow("select * from meetings where id=$1", meeting_id)
    contact = await db.fetchrow("select * from contacts where id=$1", m["contact_id"]) if m.get("contact_id") else {}
    company = await db.fetchrow("select * from companies where id=$1", m["company_id"]) if m.get("company_id") else {}
    thread = await db.fetch("select direction, body_text from messages where contact_id=$1 order by created_at", m["contact_id"]) if m.get("contact_id") else []
    offer_key = (company or {}).get("suggested_offer") or "automation"
    offer = {"key": offer_key, "name": services_cfg()["services"].get(offer_key, {}).get("name")}
    data: dict[str, Any] = {}
    if company:
        try:
            res = await get_llm().complete(BRIEF_SYSTEM, brief_user(company, contact or {}, thread, m, offer), tier="smart", max_tokens=600, temperature=0.2)
            data = res.data or {}
        except Exception as e:  # noqa: BLE001
            log.warning("brief failed: %s", e)
    start = m["start_at"].astimezone(ZoneInfo("Europe/London")) if m.get("start_at") else None
    local = m["start_at"].astimezone(ZoneInfo(m.get("timezone") or "UTC")) if m.get("start_at") else None
    e = telegram.html_escape
    lines = [f"📞 <b>CALL BOOKED</b> — {start:%a %d %b, %H:%M} UK" + (f" ({local:%H:%M} {m.get('timezone')})" if local else ""),
             f"<b>Who:</b> {e((contact or {}).get('full_name') or m.get('attendee_name') or '')}, {e((contact or {}).get('title') or '')} — {e((company or {}).get('name') or 'unknown company')} ({(company or {}).get('country') or ''})",
             f"<b>Business:</b> {e((company or {}).get('category') or '')}" + (f", {company.get('rating')}★ / {company.get('review_count')} reviews" if (company or {}).get('rating') else ""),
             f"<b>Found via:</b> {e((company or {}).get('source') or '')} — {e((company or {}).get('signal') or '')}"]
    if data:
        lines += [f"<b>Said:</b> {e(data.get('what_they_said') or '')}",
                  f"<b>Suggested:</b> {e(data.get('suggested_offer') or '')} · {e(data.get('suggested_price') or '')} · budget {e(data.get('budget_signal') or '?')}",
                  "<b>Talking points:</b>\n" + "\n".join(f"• {e(t)}" for t in (data.get("talking_points") or [])[:5])]
        if data.get("risks"):
            lines.append("<b>Watch out:</b> " + e("; ".join(data["risks"][:3])))
        if data.get("language_note"):
            lines.append(f"<b>Language:</b> {e(data['language_note'])}")
    lines += [f"<b>Phone:</b> {e((contact or {}).get('phone') or (company or {}).get('phone') or '-')} · <b>Email:</b> {e(m.get('attendee_email') or '')}",
              f"<b>Join:</b> {e(m.get('join_url') or '')}",
              "\n✍️ <b>After the call, reply to THIS message with your 2-line note</b> (service, price, advance %, go-live). I will send the proposal, contract and payment link."]
    text = "\n".join(lines)
    await db.execute("update meetings set brief=$2, brief_json=$3 where id=$1", meeting_id, text, data)
    return {"telegram": text, "data": data}
