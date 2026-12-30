"""Mailer: sends due sequence steps safely (limits, suppression, bounce guard), creates review batches in review mode."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from .. import db
from ..config import get_settings
from .base import review_mode

log = logging.getLogger("agents.mailer")
STOP_STATUSES = ("replied", "booked", "proposal", "customer", "lost", "unsubscribed", "rejected")


async def _limits() -> dict[str, Any]:
    s = get_settings()
    return {
        "daily": int(await db.get_setting("daily_send_limit", s.daily_send_limit)),
        "per_domain": int(await db.get_setting("max_send_per_domain_per_day", 25)),
        "bounce_pct": float(await db.get_setting("bounce_pause_threshold_pct", 2.0)),
    }


async def bounce_guard() -> bool:
    """Pause sending if today's bounce rate is above threshold (needs >= 20 sends to be meaningful). Returns True if paused."""
    lim = await _limits()
    row = await db.fetchrow("select coalesce(sent,0) sent, coalesce(bounced,0) bounced from metrics_daily where day=current_date")
    if not row or row["sent"] < 20:
        return False
    pct = 100.0 * row["bounced"] / max(1, row["sent"])
    if pct > lim["bounce_pct"]:
        if not await db.get_setting("paused", False):
            await db.set_setting("paused", True)
            tid = await db.create_task("sending_paused", f"Sending paused: bounce rate {pct:.1f}% today",
                                       {"sent": row["sent"], "bounced": row["bounced"], "pct": round(pct, 2)},
                                       [{"key": "resume", "label": "Resume sending"}, {"key": "keep_paused", "label": "Keep paused"}])
            from ..services import telegram
            mid = await telegram.send_message(
                f"⛔ <b>Sending paused</b>\nBounce rate today {pct:.1f}% ({row['bounced']}/{row['sent']}). Verification will be tightened automatically.",
                buttons=[[("Resume sending", f"t:{tid}:resume"), ("Keep paused", f"t:{tid}:keep_paused")]])
            if mid:
                await db.execute("update tasks set telegram_message_id=$2 where id=$1", tid, mid)
        return True
    return False


async def create_review_batch() -> dict[str, Any]:
    """Group pending sequences into one approval task (max 25) and ping Telegram."""
    rows = await db.fetch(
        """select s.id, s.language, s.offer, c.name, c.country, c.judge_score, s.steps->0->>'subject' subject
           from sequences s join companies c on c.id=s.company_id
           where s.status='pending_review' and not exists (
             select 1 from tasks t where t.type='approve_batch' and t.status='open' and t.payload->'sequence_ids' ? s.id::text)
           order by c.judge_score desc nulls last limit 25""")
    if not rows:
        return {"batch": 0}
    ids = [str(r["id"]) for r in rows]
    tid = await db.create_task("approve_batch", f"Approve {len(rows)} outreach emails", {"sequence_ids": ids, "count": len(rows)},
                               [{"key": "approve_all", "label": "Approve all"}, {"key": "reject_all", "label": "Reject all"}])
    from ..services import telegram
    lines = [f"• {telegram.html_escape(r['name'])} ({r['country']}, {r['offer']}, score {r['judge_score']}) — <i>{telegram.html_escape(r['subject'] or '')}</i>" for r in rows[:12]]
    more = f"\n…and {len(rows) - 12} more" if len(rows) > 12 else ""
    s = get_settings()
    text = (f"📝 <b>Review batch: {len(rows)} emails ready</b>\n" + "\n".join(lines) + more +
            f"\n\nOpen Tasks in the dashboard to approve or reject this batch.")
    mid = await telegram.send_message(text, buttons=[[("✅ Approve all", f"t:{tid}:approve_all"), ("❌ Reject all", f"t:{tid}:reject_all")]])
    if mid:
        await db.execute("update tasks set telegram_message_id=$2 where id=$1", tid, mid)
    return {"batch": len(rows), "task": str(tid)}


async def send_step(seq: dict[str, Any], contact: dict[str, Any], company: dict[str, Any]) -> bool:
    from ..services import resend_client, smtp_fallback, unsubscribe
    s = get_settings()
    steps = seq["steps"]
    idx = int(seq["current_step"])
    if idx >= len(steps):
        await db.execute("update sequences set status='completed' where id=$1", seq["id"])
        return False
    step = steps[idx]
    subject = step["subject"] if idx == 0 else (step["subject"] if step["subject"].lower().startswith("re:") else f"Re: {steps[0]['subject']}")
    from_email = s.resend_from_email or f"{s.resend_from_name.split()[0].lower()}@{s.resend_from_domain}"
    token = unsubscribe.make_token(contact["email"], s.dashboard_token)
    headers = {"X-Entity-Ref-ID": str(seq["id"]), "X-J64-Unsub": token}
    tags = {"sequence": str(seq["id"])[:8], "step": str(idx + 1), "country": company["country"], "offer": seq["offer"]}
    try:
        res = await resend_client.send_email(to=contact["email"], subject=subject, html=step["body_html"], text=step["body_text"],
                                             from_email=from_email, from_name=s.resend_from_name, reply_to=s.resend_reply_to, headers=headers, tags=tags)
    except Exception as e:  # noqa: BLE001
        log.warning("resend failed (%s); trying smtp fallback", e)
        try:
            res = await smtp_fallback.send_smtp(to=contact["email"], subject=subject, html=step["body_html"], text=step["body_text"],
                                                from_email=from_email, from_name=s.resend_from_name, reply_to=s.resend_reply_to, headers=headers)
        except Exception as e2:  # noqa: BLE001
            log.error("all senders failed for %s: %s", contact["email"], e2)
            await db.execute("insert into messages(sequence_id, contact_id, company_id, direction, step, from_email, to_email, subject, body_text, status, meta) "
                             "values($1,$2,$3,'out',$4,$5,$6,$7,$8,'failed',$9)",
                             seq["id"], contact["id"], company["id"], idx + 1, from_email, contact["email"], subject, step["body_text"], {"error": str(e2)[:300]})
            await db.execute("update sequences set next_send_at = now() + interval '2 hours' where id=$1", seq["id"])
            return False
    await db.execute(
        """insert into messages(sequence_id, contact_id, company_id, direction, step, from_email, to_email, subject, body_text, body_html,
                                provider, provider_message_id, thread_key, status, language, sent_at)
           values($1,$2,$3,'out',$4,$5,$6,$7,$8,$9,$10,$11,$12,'sent',$13,now())""",
        seq["id"], contact["id"], company["id"], idx + 1, from_email, contact["email"], subject, step["body_text"], step["body_html"],
        res.provider, res.id, str(contact["id"]), seq["language"])
    nxt = idx + 1
    if nxt >= len(steps):
        await db.execute("update sequences set current_step=$2, status='completed', next_send_at=null where id=$1", seq["id"], nxt)
    else:
        from .writer import local_send_time
        gap = max(1, int(steps[nxt].get("send_after_days", 4)) - int(step.get("send_after_days", 0)))
        when = local_send_time(company["country"], company.get("region"), gap)
        await db.execute("update sequences set current_step=$2, status='active', next_send_at=$3 where id=$1", seq["id"], nxt, when)
    if company["status"] in ("qualified", "later"):
        await db.set_company_status(company["id"], "contacted")
    await db.bump("sent")
    await db.bump_json("by_country", company["country"])
    await db.log_event("company", company["id"], "email_sent", {"step": idx + 1, "provider": res.provider})
    return True


async def run(max_send: int | None = None) -> dict[str, Any]:
    if await db.get_setting("paused", False):
        return {"paused": True}
    if await bounce_guard():
        return {"paused": "bounce_guard"}
    out: dict[str, Any] = {"sent": 0, "skipped": 0, "stopped": 0, "failed": 0}
    if await review_mode():
        out["review"] = await create_review_batch()
    lim = await _limits()
    sent_today = await db.fetchval("select coalesce(sent,0) from metrics_daily where day=current_date") or 0
    budget = max(0, lim["daily"] - sent_today)
    if max_send is not None:
        budget = min(budget, max_send)
    if budget == 0:
        out["skipped"] = "daily limit reached"
        return out
    rows = await db.fetch(
        """select s.*, c.status company_status from sequences s join companies c on c.id=s.company_id
           where s.status in ('approved','active') and s.next_send_at <= now()
           order by s.current_step desc, c.judge_score desc nulls last, s.next_send_at asc limit $1""", budget * 2)
    per_domain_sent: dict[str, int] = {}
    for seq in rows:
        if out["sent"] >= budget:
            break
        if seq["company_status"] in STOP_STATUSES:
            await db.execute("update sequences set status='stopped' where id=$1", seq["id"])
            out["stopped"] += 1
            continue
        contact = await db.fetchrow("select * from contacts where id=$1", seq["contact_id"])
        company = await db.fetchrow("select * from companies where id=$1", seq["company_id"])
        if not contact or not company or contact.get("unsubscribed") or await db.is_suppressed(contact.get("email"), company.get("domain")):
            await db.execute("update sequences set status='stopped' where id=$1", seq["id"])
            out["stopped"] += 1
            continue
        # a reply already exists in this thread -> hand to SDR, don't keep mailing
        if await db.fetchval("select 1 from messages where contact_id=$1 and direction='in' limit 1", contact["id"]):
            await db.execute("update sequences set status='replied' where id=$1", seq["id"])
            out["stopped"] += 1
            continue
        dom = (contact["email"].split("@")[-1]).lower()
        if per_domain_sent.get(dom, 0) >= 2:  # never more than 2 emails to the same company domain per run
            out["skipped"] += 1
            continue
        ok = await send_step(seq, contact, company)
        if ok:
            out["sent"] += 1
            per_domain_sent[dom] = per_domain_sent.get(dom, 0) + 1
        else:
            out["failed"] += 1
    return out
