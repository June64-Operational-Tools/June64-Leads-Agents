"""Async Postgres access (asyncpg). One pool per process. Thin helpers, plain SQL."""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Any, AsyncIterator, Iterable, Sequence
from uuid import UUID

import asyncpg

from .config import get_settings

log = logging.getLogger("db")
_pool: asyncpg.Pool | None = None


async def _init_conn(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=lambda v: json.dumps(v, default=str), decoder=json.loads, schema="pg_catalog")
    await conn.set_type_codec("json", encoder=lambda v: json.dumps(v, default=str), decoder=json.loads, schema="pg_catalog")


async def connect(dsn: str | None = None) -> asyncpg.Pool:
    global _pool
    if _pool is not None:
        return _pool
    s = get_settings()
    dsn = dsn or s.database_url
    if not dsn:
        raise RuntimeError("DATABASE_URL is not set")
    # Supabase transaction pooler does not support prepared statements -> statement_cache_size=0
    _pool = await asyncpg.create_pool(dsn, min_size=s.db_pool_min, max_size=s.db_pool_max, init=_init_conn,
                                      statement_cache_size=0, command_timeout=60)
    log.info("db pool ready")
    return _pool


async def close() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("db not connected; call db.connect() first")
    return _pool


@asynccontextmanager
async def tx() -> AsyncIterator[asyncpg.Connection]:
    async with pool().acquire() as conn:
        async with conn.transaction():
            yield conn


# ---------- generic helpers ----------

async def fetch(sql: str, *args: Any) -> list[dict[str, Any]]:
    rows = await pool().fetch(sql, *args)
    return [dict(r) for r in rows]


async def fetchrow(sql: str, *args: Any) -> dict[str, Any] | None:
    r = await pool().fetchrow(sql, *args)
    return dict(r) if r else None


async def fetchval(sql: str, *args: Any) -> Any:
    return await pool().fetchval(sql, *args)


async def execute(sql: str, *args: Any) -> str:
    return await pool().execute(sql, *args)


async def executemany(sql: str, args: Iterable[Sequence[Any]]) -> None:
    async with pool().acquire() as conn:
        await conn.executemany(sql, list(args))


async def run_migrations(migrations_dir) -> None:
    """Apply *.sql files in order (idempotent SQL). Used by tests and `python -m app.cli migrate`."""
    from pathlib import Path
    files = sorted(Path(migrations_dir).glob("*.sql"))
    async with pool().acquire() as conn:
        await conn.execute("create table if not exists _migrations(name text primary key, applied_at timestamptz default now())")
        done = {r["name"] for r in await conn.fetch("select name from _migrations")}
        for f in files:
            if f.name in done:
                continue
            log.info("applying migration %s", f.name)
            await conn.execute(f.read_text(encoding="utf-8"))
            await conn.execute("insert into _migrations(name) values($1)", f.name)


# ---------- settings ----------

async def get_setting(key: str, default: Any = None) -> Any:
    v = await fetchval("select value from settings where key=$1", key)
    return default if v is None else v


async def set_setting(key: str, value: Any) -> None:
    await execute("insert into settings(key,value) values($1,$2) on conflict(key) do update set value=excluded.value", key, value)


# ---------- events / metrics / runs ----------

async def log_event(entity_type: str, entity_id: UUID | str | None, event: str, payload: dict | None = None) -> None:
    await execute("insert into events(entity_type, entity_id, event, payload) values($1,$2,$3,$4)",
                  entity_type, _uuid(entity_id), event, payload or {})


async def bump(col: str, by: int = 1, day: date | None = None) -> None:
    await execute("select bump_metric($1,$2,$3)", day or datetime.now(timezone.utc).date(), col, by)


async def bump_json(col: str, key: str, by: int = 1, day: date | None = None) -> None:
    """Increment metrics_daily.<col>[key] (jsonb counters like by_country)."""
    d = day or datetime.now(timezone.utc).date()
    await execute("insert into metrics_daily(day) values($1) on conflict(day) do nothing", d)
    await execute(
        f"update metrics_daily set {col} = jsonb_set(coalesce({col},'{{}}'::jsonb), array[$2::text], "
        f"to_jsonb(coalesce(({col}->>$2)::int,0) + $3)) where day=$1", d, key, by)


async def start_run(agent: str) -> UUID:
    return await fetchval("insert into agent_runs(agent) values($1) returning id", agent)


async def finish_run(run_id: UUID, status: str = "ok", stats: dict | None = None, error: str | None = None) -> None:
    await execute("update agent_runs set finished_at=now(), status=$2, stats=$3, error=$4 where id=$1",
                  run_id, status, stats or {}, error)


# ---------- companies / contacts ----------

async def upsert_company(c: dict[str, Any]) -> tuple[UUID, bool]:
    """Insert a company or return the existing id. Dedupe on domain, then google_place_id, then (source, source_ref).
    Returns (id, created)."""
    cols = ["name", "domain", "website", "country", "region", "city", "industry", "category", "source", "source_ref",
            "search_plan_id", "signal", "signal_strength", "google_place_id", "rating", "review_count", "phone", "address",
            "employee_count", "founded_year", "tech_stack", "description", "language", "raw"]
    vals = [c.get(k) for k in cols]
    if vals[cols.index("tech_stack")] is None:
        vals[cols.index("tech_stack")] = []
    if vals[cols.index("raw")] is None:
        vals[cols.index("raw")] = {}
    async with tx() as conn:
        existing = None
        if c.get("domain"):
            existing = await conn.fetchval("select id from companies where domain=$1", c["domain"])
        if existing is None and c.get("google_place_id"):
            existing = await conn.fetchval("select id from companies where google_place_id=$1", c["google_place_id"])
        if existing is None and c.get("source_ref"):
            existing = await conn.fetchval("select id from companies where source=$1 and source_ref=$2", c["source"], c["source_ref"])
        if existing is not None:
            # enrich blanks only; keep stronger signal
            await conn.execute(
                """update companies set
                     website = coalesce(website, $2), phone = coalesce(phone, $3), address = coalesce(address, $4),
                     rating = coalesce(rating, $5), review_count = coalesce(review_count, $6),
                     google_place_id = coalesce(google_place_id, $7),
                     signal = case when $9 > signal_strength then $8 else signal end,
                     signal_strength = greatest(signal_strength, $9),
                     raw = raw || $10
                   where id=$1""",
                existing, c.get("website"), c.get("phone"), c.get("address"), c.get("rating"), c.get("review_count"),
                c.get("google_place_id"), c.get("signal"), int(c.get("signal_strength") or 0), c.get("raw") or {})
            return existing, False
        placeholders = ",".join(f"${i+1}" for i in range(len(cols)))
        new_id = await conn.fetchval(f"insert into companies({','.join(cols)}) values({placeholders}) returning id", *vals)
        return new_id, True


async def upsert_contact(company_id: UUID, ct: dict[str, Any]) -> UUID:
    email = (ct.get("email") or "").strip().lower() or None
    if email:
        existing = await fetchval("select id from contacts where lower(email)=$1", email)
        if existing:
            await execute("""update contacts set title=coalesce(title,$2), full_name=coalesce(full_name,$3),
                              linkedin_url=coalesce(linkedin_url,$4), is_decision_maker = is_decision_maker or $5 where id=$1""",
                          existing, ct.get("title"), ct.get("full_name"), ct.get("linkedin_url"), bool(ct.get("is_decision_maker")))
            return existing
    return await fetchval(
        """insert into contacts(company_id, first_name, last_name, full_name, title, email, email_status, email_source,
                                linkedin_url, phone, is_decision_maker, language)
           values($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12) returning id""",
        company_id, ct.get("first_name"), ct.get("last_name"), ct.get("full_name"), ct.get("title"), email,
        ct.get("email_status", "unverified"), ct.get("email_source"), ct.get("linkedin_url"), ct.get("phone"),
        bool(ct.get("is_decision_maker")), ct.get("language"))


async def set_company_status(company_id: UUID, status: str, **fields: Any) -> None:
    sets = ["status=$2"]
    args: list[Any] = [company_id, status]
    for k, v in fields.items():
        args.append(v)
        sets.append(f"{k}=${len(args)}")
    await execute(f"update companies set {', '.join(sets)} where id=$1", *args)


async def is_suppressed(email: str | None, domain: str | None = None) -> bool:
    if not email:
        return True
    row = await fetchrow("select 1 from suppression where email=$1 or (domain is not null and domain=$2 and reason in ('complaint','legal')) limit 1",
                         email.lower(), domain)
    return row is not None


async def suppress(email: str, reason: str, domain: str | None = None) -> None:
    await execute("insert into suppression(email, domain, reason) values($1,$2,$3) on conflict(email) do nothing", email.lower(), domain, reason)
    await execute("update contacts set unsubscribed=true where lower(email)=$1", email.lower())


# ---------- tasks (human escalations) ----------

async def create_task(type_: str, title: str, payload: dict | None = None, options: list[dict] | None = None) -> UUID:
    return await fetchval("insert into tasks(type, title, payload, options) values($1,$2,$3,$4) returning id",
                          type_, title, payload or {}, options or [])


async def resolve_task(task_id: UUID, resolution: dict, by: str = "telegram") -> None:
    await execute("update tasks set status='done', resolution=$2, resolved_by=$3, resolved_at=now() where id=$1", task_id, resolution, by)


def _uuid(v: UUID | str | None) -> UUID | None:
    if v is None:
        return None
    return v if isinstance(v, UUID) else UUID(str(v))
