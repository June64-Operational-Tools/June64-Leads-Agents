"""Manager: daily summary, weekly report, guards, re-contact scheduling, meeting outcome prompts, housekeeping."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .. import db
from ..llm.prompts import MANAGER_SYSTEM, manager_user
from ..llm.router import get_llm

log = logging.getLogger("agents.manager")


async def source_performance(days: int = 14) -> list[dict[str, Any]]:
    return await db.fetch(
        """select source, count(*) found,
                  count(*) filter (where status not in ('new','researched','rejected')) qualified,
                  count(*) filter (where status in ('replied','booked','proposal','customer')) replied,
                  count(*) filter (where status in ('booked','proposal','customer')) booked,
                  count(*) filter (where status='customer') customers
           from companies where created_at > now() - ($1 || ' days')::interval group by source order by booked desc, qualified desc""", str(days))


async def daily_summary() -> dict[str, Any]:
    from ..services import telegram
    today = await db.fetchrow("select * from metrics_daily where day=current_date") or {}
    week = await db.fetch("select * from metrics_daily where day > current_date - 7 order by day")
    open_tasks = await db.fetchval("select count(*) from tasks where status='open'")
    pipe = await db.fetchrow("select * from v_pipeline") or {}
    perf = await source_performance(14)
    lines: list[str] = []
    rec = ""
    try:
        res = await get_llm().complete(MANAGER_SYSTEM, manager_user({k: v for k, v in today.items() if k not in ("by_country", "by_source", "by_service")},
                                                                     [{k: v for k, v in w.items() if k in ("day", "found", "qualified", "sent", "replies", "positive", "meetings", "deals_won", "revenue")} for w in week],
                                                                     open_tasks, perf[:6]), tier="fast", max_tokens=500, temperature=0.3)
        lines = res.data.get("summary_lines") or []
        rec = res.data.get("recommendation") or ""
    except Exception as e:  # noqa: BLE001
        log.warning("summary llm failed: %s", e)
    e = telegram.html_escape
    text = ("📊 <b>Daily summary</b> — " + datetime.now(ZoneInfo("Europe/London")).strftime("%a %d %b") + "\n"
            f"Found {today.get('found',0)} · Qualified {today.get('qualified',0)} · Sent {today.get('sent',0)} · Replies {today.get('replies',0)} "
            f"(positive {today.get('positive',0)}) · Meetings {today.get('meetings',0)} · Deals {today.get('deals_won',0)} · Revenue {float(today.get('revenue',0) or 0):,.0f}\n"
            f"Pipeline: new {pipe.get('new',0)} → researched {pipe.get('researched',0)} → qualified {pipe.get('qualified',0)} → contacted {pipe.get('contacted',0)} → "
            f"replied {pipe.get('replied',0)} → booked {pipe.get('booked',0)} → proposal {pipe.get('proposal',0)} → customers {pipe.get('customer',0)}\n"
            f"Open tasks: {open_tasks}\n" + ("\n".join(f"• {e(l)}" for l in lines[:8]) + ("\n\n💡 " + e(rec) if rec else "")))
    await telegram.send_message(text)
    return {"sent": True, "open_tasks": open_tasks}


async def weekly_report() -> dict[str, Any]:
    from ..services import telegram
    rows = await db.fetch("select * from metrics_daily where day > current_date - 7 order by day")
    tot = {k: sum(int(r.get(k) or 0) for r in rows) for k in ("found", "qualified", "sent", "replies", "positive", "meetings", "deals_won")}
    revenue = sum(float(r.get("revenue") or 0) for r in rows)
    by_country = await db.fetch(
        """select country, count(*) filter (where status not in ('new','researched','rejected')) qualified,
                  count(*) filter (where status in ('replied','booked','proposal','customer')) replied,
                  count(*) filter (where status in ('booked','proposal','customer')) booked
           from companies where created_at > now() - interval '28 days' group by country order by booked desc, replied desc limit 8""")
    perf = await source_performance(28)
    lang = await db.fetch(
        """select s.language_mode, count(*) sent, count(*) filter (where s.status='replied') replied from sequences s
           where s.created_at > now() - interval '28 days' and s.status in ('active','completed','replied','stopped') group by s.language_mode""")
    e = telegram.html_escape
    reply_rate = (100.0 * tot["replies"] / tot["sent"]) if tot["sent"] else 0
    text = (f"📈 <b>Weekly report</b>\nSent {tot['sent']} · Replies {tot['replies']} ({reply_rate:.1f}%) · Positive {tot['positive']} · Meetings {tot['meetings']} · "
            f"Deals {tot['deals_won']} · Revenue {revenue:,.0f}\n\n<b>Countries (28d):</b>\n" +
            "\n".join(f"• {r['country']}: qualified {r['qualified']}, replied {r['replied']}, booked {r['booked']}" for r in by_country) +
            "\n\n<b>Sources (28d):</b>\n" + "\n".join(f"• {e(r['source'])}: found {r['found']}, qualified {r['qualified']}, booked {r['booked']}" for r in perf[:8]) +
            "\n\n<b>Language modes:</b>\n" + "\n".join(f"• {r['language_mode']}: {r['sent']} sequences, {r['replied']} replied" for r in lang))
    await telegram.send_message(text)
    # auto-disable plans that produced 100+ leads and zero qualified in 28 days
    n = await db.execute("""update search_plans set enabled=false where enabled and results_total >= 100 and qualified_total = 0
                            and last_run_at < now() - interval '14 days'""")
    return {"sent": True, "plans_disabled": n}


async def recontact_due() -> int:
    rows = await db.fetch("select id from companies where status='later' and recontact_at is not null and recontact_at <= now() limit 100")
    for r in rows:
        await db.execute("update companies set status='qualified', recontact_at=null, raw = raw || '{\"recontact\": true}'::jsonb where id=$1", r["id"])
    return len(rows)


async def ask_meeting_outcomes() -> int:
    """Meetings that ended >2h ago without a note: ask once on Telegram."""
    from ..services import telegram
    rows = await db.fetch(
        """select m.*, c.name company_name from meetings m left join companies c on c.id=m.company_id
           where m.status in ('scheduled','rescheduled') and m.end_at < now() - interval '2 hours' and m.outcome_asked_at is null limit 10""")
    for m in rows:
        tid = await db.create_task("meeting_outcome", f"How did the call with {m.get('company_name') or m.get('attendee_name')} go?", {"meeting_id": str(m["id"])},
                                   [{"key": "no_show", "label": "No-show"}, {"key": "lost", "label": "Not a fit"}])
        mid = await telegram.send_message(
            f"❓ How did the call with <b>{telegram.html_escape(m.get('company_name') or m.get('attendee_name') or '')}</b> go?\n"
            f"Open Meetings in the dashboard and add your 2-line note (service, price, advance %, go-live) to start the proposal.",
            buttons=[[("No-show", f"t:{tid}:no_show"), ("Not a fit", f"t:{tid}:lost")]])
        await db.execute("update meetings set outcome_asked_at=now(), telegram_message_id=coalesce($2, telegram_message_id) where id=$1", m["id"], mid)
        if mid:
            await db.execute("update tasks set telegram_message_id=$2 where id=$1", tid, mid)
    return len(rows)


async def housekeeping() -> dict[str, int]:
    a = await db.execute("delete from llm_cache where created_at < now() - interval '30 days'")
    b = await db.execute("delete from events where created_at < now() - interval '120 days'")
    c = await db.execute("update tasks set status='expired' where status='open' and type in ('approve_batch') and created_at < now() - interval '3 days'")
    # no-shows: meetings whose outcome task expired unanswered after 3 days stay 'scheduled' but we stop asking
    return {"cache_deleted": _n(a), "events_deleted": _n(b), "tasks_expired": _n(c)}


def _n(status: str) -> int:
    try:
        return int(status.split()[-1])
    except Exception:  # noqa: BLE001
        return 0


async def hourly() -> dict[str, Any]:
    return {"recontacted": await recontact_due(), "outcomes_asked": await ask_meeting_outcomes()}


async def daily() -> dict[str, Any]:
    out = await daily_summary()
    out.update(await housekeeping())
    if datetime.now(ZoneInfo("Europe/London")).weekday() == 0:
        out.update(await weekly_report())
    return out
