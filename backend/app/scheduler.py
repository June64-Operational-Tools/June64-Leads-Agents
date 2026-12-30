"""In-process scheduler (APScheduler). One instance per deployment (RUN_SCHEDULER=1)."""
from __future__ import annotations

import logging
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .agents import closer, judge, mailer, manager, researcher, scout, sdr, strategist, writer
from .agents.base import run_agent

log = logging.getLogger("scheduler")
_sched: AsyncIOScheduler | None = None

AGENTS: dict[str, Any] = {
    "strategist": lambda: run_agent("strategist", strategist.run),
    "scout": lambda: run_agent("scout", scout.run),
    "researcher": lambda: run_agent("researcher", researcher.run),
    "judge": lambda: run_agent("judge", judge.run),
    "writer": lambda: run_agent("writer", writer.run),
    "mailer": lambda: run_agent("mailer", mailer.run),
    "sdr": lambda: run_agent("sdr", sdr_cycle),
    "closer": lambda: run_agent("closer", closer.run),
    "manager": lambda: run_agent("manager", manager.daily),
}


async def sdr_cycle() -> dict[str, Any]:
    """Poll Resend inbound + IMAP (whichever is configured), then classify any unprocessed inbound messages."""
    from . import db
    from .config import get_settings
    from .services import imap_reader, resend_inbound
    out = {"resend": 0, "imap": 0, "handled": 0, "errors": 0}
    s = get_settings()
    if s.resend_api_key:
        try:
            known = {r["provider_message_id"] for r in await db.fetch(
                "select provider_message_id from messages where direction='in' and provider_message_id is not null order by created_at desc limit 500")}
            known |= {(r["meta"] or {}).get("resend_receiving_id") for r in await db.fetch(
                "select meta from messages where direction='in' and meta ? 'resend_receiving_id' order by created_at desc limit 500")}
            for inbound in await resend_inbound.fetch_new(known):
                if await sdr.intake(inbound):
                    out["resend"] += 1
        except Exception as e:  # noqa: BLE001
            log.warning("resend inbound poll failed: %s", e)
    if s.imap_user and s.imap_password:
        try:
            for inbound in await imap_reader.fetch_unseen():
                if await sdr.intake(inbound):
                    out["imap"] += 1
        except Exception as e:  # noqa: BLE001
            log.warning("imap poll failed: %s", e)
    rows = await db.fetch("select id from messages where direction='in' and classification is null order by created_at asc limit 30")
    for r in rows:
        try:
            await sdr.handle_reply(str(r["id"]))
            out["handled"] += 1
        except Exception as e:  # noqa: BLE001
            out["errors"] += 1
            log.warning("handle_reply %s failed: %s", r["id"], e)
            await db.execute("update messages set classification='other', needs_human=true, meta = meta || $2 where id=$1", r["id"], {"error": str(e)[:300]})
    return out


async def pipeline_tick() -> dict[str, Any]:
    """Research -> judge -> write in one pass so fresh leads flow without waiting for separate timers."""
    a = await run_agent("researcher", researcher.run)
    b = await run_agent("judge", judge.run)
    c = await run_agent("writer", writer.run)
    return {"researcher": a, "judge": b, "writer": c}


def start() -> AsyncIOScheduler:
    global _sched
    if _sched:
        return _sched
    s = AsyncIOScheduler(timezone="Europe/London", job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 600})
    s.add_job(AGENTS["strategist"], CronTrigger(day_of_week="mon", hour=4, minute=30), id="strategist")
    s.add_job(AGENTS["scout"], CronTrigger(hour=5, minute=0), id="scout_daily")
    s.add_job(lambda: run_agent("scout", scout.run, max_plans=6, only_sources=["serper_jobs", "meta_ads"]), IntervalTrigger(hours=2), id="scout_intent")
    s.add_job(pipeline_tick, IntervalTrigger(minutes=15), id="pipeline")
    s.add_job(AGENTS["mailer"], IntervalTrigger(minutes=5), id="mailer")
    s.add_job(AGENTS["sdr"], IntervalTrigger(minutes=3), id="sdr")
    s.add_job(AGENTS["closer"], IntervalTrigger(hours=1), id="closer")
    s.add_job(lambda: run_agent("manager", manager.hourly, alert_on_error=False), IntervalTrigger(hours=1), id="manager_hourly")
    s.add_job(AGENTS["manager"], CronTrigger(hour=9, minute=0), id="manager_daily")
    s.start()
    _sched = s
    log.info("scheduler started with %d jobs", len(s.get_jobs()))
    return s


def stop() -> None:
    global _sched
    if _sched:
        _sched.shutdown(wait=False)
        _sched = None
