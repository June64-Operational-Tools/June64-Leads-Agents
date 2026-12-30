"""Dashboard JSON API consumed by the Next.js frontend (see frontend/src/lib/api.ts). All routes require the bearer token."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from . import db

router = APIRouter()

SETTING_KEYS = {"review_mode", "paused", "daily_send_limit", "max_send_per_domain_per_day", "bounce_pause_threshold_pct",
                "proposal_approval_threshold_gbp", "recontact_after_days"}
AGENT_NAMES = {"strategist", "scout", "researcher", "judge", "writer", "mailer", "sdr", "closer", "manager"}
EMPTY_METRICS = {k: 0 for k in ("found", "researched", "qualified", "rejected", "sent", "delivered", "bounced", "replies", "positive",
                                "unsubscribes", "meetings", "proposals", "deals_won", "revenue")} | {"by_country": {}, "by_source": {}, "by_service": {}}


def enc(x: Any) -> Any:
    return jsonable_encoder(x)


def _uuid(v: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(v))
    except ValueError as e:
        raise HTTPException(status_code=400, detail="invalid id") from e


# ------------------------------------------------------------------ overview / metrics

async def _settings_dict() -> dict[str, Any]:
    rows = await db.fetch("select key, value from settings")
    return {r["key"]: r["value"] for r in rows}


async def _metrics(days: int) -> list[dict[str, Any]]:
    rows = await db.fetch("select * from metrics_daily where day >= current_date - $1::int order by day", days)
    return [{**EMPTY_METRICS, **r} for r in rows]


@router.get("/overview")
async def overview() -> Any:
    pipeline = await db.fetchrow("select * from v_pipeline") or {}
    today = await db.fetchrow("select * from metrics_daily where day=current_date")
    week = await _metrics(7)
    open_tasks = await db.fetch("select * from tasks where status='open' order by created_at desc limit 20")
    events = await db.fetch(
        """select e.id, e.event as type, e.entity_id as company_id, c.name as company_name, e.payload, e.created_at,
                  coalesce(c.name, e.entity_type) || ' · ' || e.event as summary
           from events e left join companies c on e.entity_type='company' and c.id=e.entity_id
           order by e.created_at desc limit 30""")
    runs = await db.fetch("select * from agent_runs order by started_at desc limit 10")
    settings = await _settings_dict()
    return enc({
        "pipeline": {k: int(v or 0) for k, v in pipeline.items()},
        "today": {**EMPTY_METRICS, **(today or {"day": datetime.now(timezone.utc).date()})},
        "week": week,
        "open_tasks": open_tasks,
        "recent_events": events,
        "runs": runs,
        "settings": {"review_mode": bool(settings.get("review_mode", True)), "paused": bool(settings.get("paused", False)),
                     "daily_send_limit": int(settings.get("daily_send_limit", 30))},
        "sent_today": int((today or {}).get("sent") or 0),
    })


@router.get("/metrics/daily")
async def metrics_daily(days: int = Query(30, ge=1, le=365)) -> Any:
    return enc(await _metrics(days))


# ------------------------------------------------------------------ leads

@router.get("/leads")
async def leads(status: str | None = None, country: str | None = None, source: str | None = None, service: str | None = None,
                q: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)) -> Any:
    where, args = ["true"], []

    def add(cond: str, val: Any) -> None:
        args.append(val)
        where.append(cond.replace("?", f"${len(args)}"))

    if status:
        add("c.status = ?", status)
    if country:
        add("c.country = ?", country.upper())
    if source:
        add("c.source = ?", source)
    if service:
        add("c.suggested_offer = ?", service)
    if q:
        add("(c.name ilike ? or c.domain ilike ? or c.city ilike ?)", f"%{q}%")
        where[-1] = where[-1].replace(f"${len(args)}", f"${len(args)}")  # same param reused three times
    w = " and ".join(where)
    total = await db.fetchval(f"select count(*) from companies c where {w}", *args)
    args2 = [*args, page_size, (page - 1) * page_size]
    rows = await db.fetch(
        f"""select c.*, (select count(*) from contacts k where k.company_id=c.id) as contact_count,
                   (select max(coalesce(m.sent_at, m.received_at, m.created_at)) from messages m where m.company_id=c.id) as last_message_at
            from companies c where {w} order by c.updated_at desc limit ${len(args) + 1} offset ${len(args) + 2}""", *args2)
    return enc({"items": rows, "total": int(total or 0)})


@router.get("/leads/{company_id}")
async def lead_detail(company_id: str) -> Any:
    cid = _uuid(company_id)
    company = await db.fetchrow("select * from companies where id=$1", cid)
    if not company:
        raise HTTPException(status_code=404, detail="lead not found")
    contacts, sequences, messages, meetings, deals, events = await asyncio.gather(
        db.fetch("select * from contacts where company_id=$1 order by is_decision_maker desc, created_at", cid),
        db.fetch("select * from sequences where company_id=$1 order by created_at desc", cid),
        db.fetch("select * from messages where company_id=$1 order by coalesce(sent_at, received_at, created_at)", cid),
        db.fetch("select * from meetings where company_id=$1 order by start_at desc", cid),
        db.fetch("select * from deals where company_id=$1 order by created_at desc", cid),
        db.fetch("select id, event as type, entity_id as company_id, payload, created_at, event as summary from events where entity_type='company' and entity_id=$1 order by created_at desc limit 50", cid),
    )
    company["contact_count"] = len(contacts)
    return enc({"company": company, "contacts": contacts, "sequences": sequences, "messages": messages, "meetings": meetings, "deals": deals, "events": events})


class LeadActionBody(BaseModel):
    action: Literal["approve", "reject", "later", "requalify", "stop_sequence", "start_sequence"]
    reason: str | None = None


@router.post("/leads/{company_id}/action")
async def lead_action(company_id: str, body: LeadActionBody) -> dict[str, bool]:
    cid = _uuid(company_id)
    if not await db.fetchval("select 1 from companies where id=$1", cid):
        raise HTTPException(status_code=404, detail="lead not found")
    a = body.action
    if a == "approve":
        await db.execute("update sequences set status='approved' where company_id=$1 and status in ('pending_review','draft','paused')", cid)
    elif a == "reject":
        await db.execute("update sequences set status='stopped' where company_id=$1 and status not in ('completed','stopped')", cid)
        await db.set_company_status(cid, "rejected", judge_reason=body.reason or "Rejected by human")
    elif a == "later":
        days = int(await db.get_setting("recontact_after_days", 60))
        await db.execute("update sequences set status='paused' where company_id=$1 and status in ('approved','active','pending_review')", cid)
        await db.execute("update companies set status='later', recontact_at=$2 where id=$1", cid, datetime.now(timezone.utc) + timedelta(days=days))
    elif a == "requalify":
        await db.set_company_status(cid, "researched", judge_score=None, judge_fit=None, judge_reason=None)
    elif a == "stop_sequence":
        await db.execute("update sequences set status='stopped' where company_id=$1 and status not in ('completed','stopped')", cid)
    elif a == "start_sequence":
        await db.execute("update sequences set status='approved' where company_id=$1 and status in ('paused','stopped','draft','pending_review')", cid)
    await db.log_event("company", cid, f"human_{a}", {"reason": body.reason})
    return {"ok": True}


# ------------------------------------------------------------------ messages

@router.get("/messages")
async def messages(needs_human: bool | None = None, direction: Literal["in", "out"] | None = None,
                   page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)) -> Any:
    where, args = ["true"], []
    if needs_human is not None:
        args.append(needs_human)
        where.append(f"m.needs_human = ${len(args)}")
    if direction:
        args.append(direction)
        where.append(f"m.direction = ${len(args)}")
    w = " and ".join(where)
    total = await db.fetchval(f"select count(*) from messages m where {w}", *args)
    rows = await db.fetch(
        f"""select m.*, c.name as company_name, k.full_name as contact_name
            from messages m left join companies c on c.id=m.company_id left join contacts k on k.id=m.contact_id
            where {w} order by coalesce(m.received_at, m.sent_at, m.created_at) desc limit ${len(args) + 1} offset ${len(args) + 2}""",
        *args, page_size, (page - 1) * page_size)
    return enc({"items": rows, "total": int(total or 0)})


class ReplyBody(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    send: bool = True


@router.post("/messages/{message_id}/reply")
async def reply(message_id: str, body: ReplyBody) -> Any:
    mid = _uuid(message_id)
    msg = await db.fetchrow("select id, direction from messages where id=$1", mid)
    if not msg or msg["direction"] != "in":
        raise HTTPException(status_code=404, detail="inbound message not found")
    if not body.send:
        await db.execute("update messages set ai_draft=$2 where id=$1", mid, body.text)
        return {"ok": True, "message_id": str(mid)}
    from .agents import sdr
    out_id = await sdr.send_reply(str(mid), body.text, by="dashboard")
    await db.execute("update messages set needs_human=false where id=$1", mid)
    return {"ok": bool(out_id), "message_id": str(out_id or "")}


class ClassifyBody(BaseModel):
    classification: str = Field(min_length=1, max_length=40)


@router.post("/messages/{message_id}/classify")
async def classify(message_id: str, body: ClassifyBody) -> dict[str, bool]:
    mid = _uuid(message_id)
    await db.execute("update messages set classification=$2, classification_conf=1.0, needs_human=false where id=$1", mid, body.classification)
    return {"ok": True}


# ------------------------------------------------------------------ meetings

@router.get("/meetings")
async def meetings(status: str | None = None) -> Any:
    if status:
        rows = await db.fetch("select m.*, c.name company_name from meetings m left join companies c on c.id=m.company_id where m.status=$1 order by m.start_at desc limit 200", status)
    else:
        rows = await db.fetch("select m.*, c.name company_name from meetings m left join companies c on c.id=m.company_id order by m.start_at desc limit 200")
    return enc(rows)


class NoteBody(BaseModel):
    note: str = Field(min_length=2, max_length=2000)


@router.post("/meetings/{meeting_id}/note")
async def meeting_note(meeting_id: str, body: NoteBody) -> Any:
    from .agents import closer
    res = await closer.on_meeting_note(_uuid(meeting_id), body.note, by="dashboard")
    return enc({"ok": True, **{k: v for k, v in res.items() if k in ("deal_id", "lost")}})


# ------------------------------------------------------------------ deals

@router.get("/deals")
async def deals(stage: str | None = None) -> Any:
    base = """select d.*, c.name company_name, k.full_name contact_name
              from deals d left join companies c on c.id=d.company_id left join contacts k on k.id=d.contact_id"""
    rows = await db.fetch(base + " where d.stage=$1 order by d.updated_at desc limit 200", stage) if stage else \
        await db.fetch(base + " order by d.updated_at desc limit 200")
    return enc(rows)


class DealActionBody(BaseModel):
    action: Literal["approve", "resend", "mark_signed", "mark_lost", "mark_paid"]
    reason: str | None = None


@router.post("/deals/{deal_id}/action")
async def deal_action(deal_id: str, body: DealActionBody) -> dict[str, bool]:
    did = _uuid(deal_id)
    deal = await db.fetchrow("select id, company_id, stage from deals where id=$1", did)
    if not deal:
        raise HTTPException(status_code=404, detail="deal not found")
    a = body.action
    if a in ("approve", "resend"):
        from .agents import closer
        await closer.send_proposal(did)
    elif a == "mark_signed":
        await db.execute("update deals set stage='signed', signed_at=coalesce(signed_at, now()) where id=$1", did)
    elif a == "mark_lost":
        await db.execute("update deals set stage='lost', loss_reason=$2 where id=$1", did, body.reason or "marked lost")
        await db.set_company_status(deal["company_id"], "lost")
    elif a == "mark_paid":
        await db.execute("update deals set stage='advance_paid', paid_at=coalesce(paid_at, now()) where id=$1", did)
        await db.set_company_status(deal["company_id"], "customer")
        await db.bump("deals_won")
    await db.log_event("deal", did, f"human_{a}", {"reason": body.reason})
    return {"ok": True}


# ------------------------------------------------------------------ tasks

@router.get("/tasks")
async def tasks_list(status: Literal["open", "done", "all"] = "open") -> Any:
    if status == "all":
        rows = await db.fetch("select * from tasks order by created_at desc limit 200")
    else:
        rows = await db.fetch("select * from tasks where status=$1 order by created_at desc limit 200", status)
    return enc(rows)


class ResolveBody(BaseModel):
    option_key: str = Field(min_length=1, max_length=40)
    note: str | None = None


@router.post("/tasks/{task_id}/resolve")
async def task_resolve(task_id: str, body: ResolveBody) -> Any:
    from .agents import tasks
    res = await tasks.resolve(_uuid(task_id), body.option_key, note=body.note, by="dashboard")
    if res.get("error"):
        raise HTTPException(status_code=400, detail=res["error"])
    return {"ok": True}


# ------------------------------------------------------------------ settings

@router.get("/settings")
async def settings_get() -> Any:
    return enc(await _settings_dict())


@router.patch("/settings")
async def settings_patch(patch: dict[str, Any]) -> dict[str, bool]:
    bad = set(patch) - SETTING_KEYS
    if bad:
        raise HTTPException(status_code=400, detail=f"unknown settings: {sorted(bad)}")
    for k, v in patch.items():
        await db.set_setting(k, v)
    return {"ok": True}


# ------------------------------------------------------------------ search plans

class SearchPlanIn(BaseModel):
    name: str
    source: str
    query: dict[str, Any] = Field(default_factory=dict)
    country: str = Field(min_length=2, max_length=2)
    city: str | None = None
    service: str
    priority: int = 5
    enabled: bool = True
    cadence_hours: int = 24


@router.get("/search-plans")
async def search_plans() -> Any:
    return enc(await db.fetch("select * from search_plans order by priority, name"))


@router.post("/search-plans")
async def search_plan_create(plan: SearchPlanIn) -> Any:
    row = await db.fetchrow(
        """insert into search_plans(name, source, query, country, city, service, priority, enabled, cadence_hours)
           values($1,$2,$3,$4,$5,$6,$7,$8,$9) returning *""",
        plan.name, plan.source, plan.query, plan.country.upper(), plan.city, plan.service, plan.priority, plan.enabled, plan.cadence_hours)
    return enc(row)


@router.patch("/search-plans/{plan_id}")
async def search_plan_patch(plan_id: str, patch: dict[str, Any]) -> Any:
    pid = _uuid(plan_id)
    allowed = {"name", "source", "query", "country", "city", "service", "priority", "enabled", "cadence_hours"}
    fields = {k: v for k, v in patch.items() if k in allowed}
    if not fields:
        raise HTTPException(status_code=400, detail="nothing to update")
    sets = ", ".join(f"{k}=${i + 2}" for i, k in enumerate(fields))
    row = await db.fetchrow(f"update search_plans set {sets} where id=$1 returning *", pid, *fields.values())
    if not row:
        raise HTTPException(status_code=404, detail="plan not found")
    return enc(row)


# ------------------------------------------------------------------ runs / agents

@router.get("/runs")
async def runs(limit: int = Query(50, ge=1, le=500)) -> Any:
    return enc(await db.fetch("select * from agent_runs order by started_at desc limit $1", limit))


@router.post("/agents/{name}/run")
async def run_agent_now(name: str) -> dict[str, Any]:
    if name not in AGENT_NAMES:
        raise HTTPException(status_code=404, detail="unknown agent")
    from . import scheduler
    task = asyncio.create_task(scheduler.AGENTS[name]())
    rid = str(uuid.uuid4())
    task.set_name(f"manual:{name}:{rid}")
    return {"ok": True, "run_id": rid}
