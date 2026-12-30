"""FastAPI entrypoint: dashboard API, provider webhooks, unsubscribe, file serving, scheduler lifecycle.

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000
Env:  RUN_SCHEDULER=1 (default) starts the in-process APScheduler; set 0 on extra replicas.
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .api_dashboard import router as dashboard_router
from .config import REPO_DIR, get_settings

log = logging.getLogger("main")
VERSION = "0.1.0"


# ------------------------------------------------------------------ lifecycle

@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    logging.basicConfig(level=getattr(logging, s.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    await db.connect()
    await db.run_migrations(REPO_DIR / "supabase" / "migrations")
    # runs left 'running' by a crashed/killed process are not running any more
    await db.execute("update agent_runs set status='error', finished_at=now(), error='interrupted (process restarted)' where status='running' and started_at < now() - interval '30 minutes'")
    from .services import storage
    storage.storage_dir().mkdir(parents=True, exist_ok=True)
    app.mount("/files", StaticFiles(directory=str(storage.storage_dir())), name="files")

    if os.environ.get("RUN_SCHEDULER", "1") == "1":
        from . import scheduler
        scheduler.start()
    if s.telegram_bot_token and s.telegram_webhook_secret and s.public_base_url.startswith("https://"):
        from .services import telegram
        ok = await telegram.set_webhook(f"{s.public_base_url.rstrip('/')}/webhooks/telegram", s.telegram_webhook_secret)
        log.info("telegram webhook %s", "set" if ok else "NOT set")
    log.info("june64 backend %s ready (env=%s, dry_run=%s)", VERSION, s.env, s.dry_run)
    try:
        yield
    finally:
        try:
            from . import scheduler
            scheduler.stop()
        except Exception:  # noqa: BLE001
            pass
        await db.close()


app = FastAPI(title="June64 Lead-Gen Agents", version=VERSION, lifespan=lifespan, docs_url="/docs" if get_settings().env == "dev" else None)


# ------------------------------------------------------------------ auth for /api/*

async def require_token(authorization: str | None = Header(default=None)) -> None:
    s = get_settings()
    expected = f"Bearer {s.dashboard_token}"
    if not s.dashboard_token or s.dashboard_token == "change-me" or not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


app.include_router(dashboard_router, prefix="/api", dependencies=[Depends(require_token)])


@app.get("/api/health")
async def health() -> dict[str, Any]:
    """Unauthenticated health check (used by the dashboard and uptime monitors)."""
    try:
        await db.fetchval("select 1")
        dbs = "ok"
    except Exception as e:  # noqa: BLE001
        dbs = f"error: {type(e).__name__}"
    return {"ok": dbs == "ok", "db": dbs, "version": VERSION}


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"service": "june64-leadgen", "version": VERSION}


# ------------------------------------------------------------------ webhooks

def _require_secret(configured: str, name: str) -> None:
    if not configured:
        raise HTTPException(status_code=503, detail=f"{name} webhook secret not configured")


@app.post("/webhooks/resend")
async def resend_webhook(request: Request) -> dict[str, Any]:
    from .agents import sdr
    from .services import resend_client
    s = get_settings()
    body = await request.body()
    _require_secret(s.resend_webhook_secret, "Resend")
    if not resend_client.verify_webhook(body, dict(request.headers), s.resend_webhook_secret):
        raise HTTPException(status_code=401, detail="bad signature")
    payload = await request.json()
    event_type, data = resend_client.parse_resend_event(payload)
    if event_type == "email.received":
        inbound = resend_client.inbound_from_payload(data)
        if not (inbound.text or inbound.html):
            email_id = data.get("email_id") or data.get("id")
            if email_id:
                inbound = await resend_client.fetch_inbound(str(email_id))
        mid = await sdr.intake(inbound)
        if mid:
            asyncio.create_task(_safe(sdr.handle_reply(mid), "handle_reply"))
        return {"ok": True, "stored": bool(mid)}
    await sdr.on_delivery_event(event_type, data)
    return {"ok": True, "event": event_type}


@app.post("/webhooks/calcom")
async def calcom_webhook(request: Request, x_cal_signature_256: str | None = Header(default=None)) -> dict[str, Any]:
    from .agents import sdr
    from .services import calcom
    s = get_settings()
    body = await request.body()
    _require_secret(s.calcom_webhook_secret, "Cal.com")
    if not calcom.verify_webhook(body, x_cal_signature_256, s.calcom_webhook_secret):
        raise HTTPException(status_code=401, detail="bad signature")
    trigger, booking = calcom.parse_webhook(await request.json())
    if not booking:
        return {"ok": True, "ignored": trigger}
    return {"ok": True, **(await sdr.on_booking(trigger, booking))}


@app.post("/webhooks/stripe")
async def stripe_webhook(request: Request, stripe_signature: str | None = Header(default=None)) -> dict[str, Any]:
    from .agents import closer
    from .services import stripe_client
    s = get_settings()
    body = await request.body()
    _require_secret(s.stripe_webhook_secret, "Stripe")
    try:
        event = stripe_client.verify_webhook(body, stripe_signature or "", s.stripe_webhook_secret)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=401, detail=f"bad signature: {type(e).__name__}") from e
    ev = stripe_client.parse_payment_event(event)
    if not ev:
        return {"ok": True, "ignored": event.get("type")}
    return {"ok": True, **(await closer.on_payment(ev))}


@app.post("/webhooks/telegram")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Button presses -> task resolution; replies to our alerts -> post-call notes or custom replies; a few slash commands."""
    from .agents import closer, tasks
    from .services import telegram
    s = get_settings()
    if not telegram.verify_secret(x_telegram_bot_api_secret_token, s.telegram_webhook_secret):
        raise HTTPException(status_code=401, detail="bad secret")
    upd = await request.json()

    cq = upd.get("callback_query")
    if cq:
        chat_id = str(((cq.get("message") or {}).get("chat") or {}).get("id") or "")
        if chat_id != str(s.telegram_chat_id):
            await telegram.answer_callback(cq["id"], "Not authorised")
            return {"ok": True}
        data = str(cq.get("data") or "")
        if data.startswith("t:"):
            _, tid, key = (data.split(":", 2) + ["", ""])[:3]
            res = await tasks.resolve(tid, key, by=f"telegram:{(cq.get('from') or {}).get('username') or 'user'}")
            await telegram.answer_callback(cq["id"], "Done" if res.get("ok") else str(res.get("error") or "Failed")[:180])
        else:
            await telegram.answer_callback(cq["id"], "Unknown button")
        return {"ok": True}

    msg = upd.get("message") or upd.get("edited_message")
    if not msg:
        return {"ok": True}
    chat_id = str((msg.get("chat") or {}).get("id") or "")
    if chat_id != str(s.telegram_chat_id):
        return {"ok": True}
    text = (msg.get("text") or "").strip()
    replied = msg.get("reply_to_message") or {}
    if replied.get("message_id") and text:
        rid = int(replied["message_id"])
        meeting = await db.fetchrow("select id from meetings where telegram_message_id=$1", rid)
        if meeting:
            res = await closer.on_meeting_note(meeting["id"], text, by="telegram")
            await telegram.send_message("✅ Noted." + (" Proposal flow started." if not res.get("lost") else " Marked as lost."))
            return {"ok": True}
        task = await db.fetchrow("select id, type, status from tasks where telegram_message_id=$1", rid)
        if task and task["status"] == "open":
            if task["type"] == "escalation":
                res = await tasks.resolve(task["id"], "send_custom", note=text, by="telegram")
                await telegram.send_message("✅ Sent your reply." if res.get("ok") else f"❌ {res.get('error')}")
            elif task["type"] == "meeting_outcome":
                mid = (await db.fetchrow("select payload from tasks where id=$1", task["id"]) or {}).get("payload", {}).get("meeting_id")
                if mid:
                    res = await closer.on_meeting_note(mid, text, by="telegram")
                    await tasks.resolve(task["id"], "note", note=text, by="telegram")
                    await telegram.send_message("✅ Noted." + (" Proposal flow started." if not res.get("lost") else " Marked as lost."))
            return {"ok": True}

    if text.startswith("/"):
        cmd = text.split()[0].lower().split("@")[0]
        if cmd == "/pause":
            await db.set_setting("paused", True)
            await telegram.send_message("⏸ Paused. Nothing will be sent until /resume.")
        elif cmd == "/resume":
            await db.set_setting("paused", False)
            await telegram.send_message("▶️ Resumed.")
        elif cmd == "/review_off":
            await db.set_setting("review_mode", False)
            await telegram.send_message("Review mode OFF: emails go out without batch approval.")
        elif cmd == "/review_on":
            await db.set_setting("review_mode", True)
            await telegram.send_message("Review mode ON: batches need your approval.")
        elif cmd == "/status":
            from .agents import manager
            await manager.daily_summary()
        elif cmd in ("/start", "/help"):
            await telegram.send_message("Commands: /status /pause /resume /review_on /review_off\n"
                                        "Reply to a call alert with your 2-line note to start the proposal.")
        else:
            await telegram.send_message("Unknown command. Try /help")
    return {"ok": True}


# ------------------------------------------------------------------ unsubscribe + misc pages

async def _unsubscribe(token: str) -> HTMLResponse:
    from .services import unsubscribe
    email = unsubscribe.parse_token(token, get_settings().dashboard_token)
    if not email:
        return HTMLResponse("<h3>Invalid link</h3>", status_code=400)
    c = await db.fetchrow("select id, company_id from contacts where lower(email)=$1", email.lower())
    comp = await db.fetchrow("select domain from companies where id=$1", c["company_id"]) if c else None
    await db.suppress(email, "unsubscribe", comp["domain"] if comp else None)
    if c:
        await db.execute("update contacts set unsubscribed=true where id=$1", c["id"])
        await db.execute("update sequences set status='stopped' where contact_id=$1 and status not in ('completed','stopped')", c["id"])
        await db.set_company_status(c["company_id"], "unsubscribed")
    await db.bump("unsubscribes")
    return HTMLResponse("<html><body style='font-family:sans-serif;max-width:520px;margin:60px auto'>"
                        "<h3>You're unsubscribed</h3><p>We won't email you again. Sorry for the interruption.</p>"
                        "<p style='color:#777'>June64 Ltd · 124-128 City Road, London EC1V 2NX</p></body></html>")


@app.get("/u/{token}", response_class=HTMLResponse)
async def unsubscribe_get(token: str) -> HTMLResponse:
    return await _unsubscribe(token)


@app.post("/u/{token}", response_class=HTMLResponse)
async def unsubscribe_post(token: str) -> HTMLResponse:  # RFC 8058 one-click
    return await _unsubscribe(token)


@app.get("/paid", response_class=HTMLResponse)
async def paid_page() -> HTMLResponse:
    return HTMLResponse("<html><body style='font-family:sans-serif;max-width:560px;margin:60px auto'>"
                        "<h2>Thank you — payment received</h2><p>Your project is now scheduled. You'll receive a kick-off email from the June64 team shortly.</p>"
                        "<p style='color:#777'>June64 Ltd · hello@june64.uk</p></body></html>")


# ------------------------------------------------------------------ helpers

async def _safe(coro, name: str) -> None:
    try:
        await coro
    except Exception as e:  # noqa: BLE001
        log.error("background %s failed: %s", name, e)


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})
