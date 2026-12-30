"""API surface tests: auth, health, unsubscribe, webhook signature gates, Telegram routing. No database: db helpers are monkeypatched."""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app import db, main
from app.config import Settings
from app.services import unsubscribe

TOKEN = "test-dashboard-token-0123456789"


@pytest.fixture
def settings(monkeypatch):
    s = Settings.model_construct(dashboard_token=TOKEN, telegram_webhook_secret="tg-secret", telegram_chat_id="42", telegram_bot_token="1:x",
                                 resend_webhook_secret="", calcom_webhook_secret="", stripe_webhook_secret="", env="test", dry_run=True,
                                 log_level="INFO", public_base_url="http://testserver")
    monkeypatch.setattr(main, "get_settings", lambda: s)
    import app.api_dashboard as dash
    monkeypatch.setattr("app.services.telegram.get_settings", lambda: s)
    return s


@pytest.fixture
async def client(settings):
    # bypass lifespan (no db); exercise routes directly
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://testserver") as c:
        yield c


async def test_health_reports_db_error_without_pool(client, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("db not connected")
    monkeypatch.setattr(db, "fetchval", boom)
    r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is False and r.json()["db"].startswith("error")


async def test_api_requires_bearer_token(client, monkeypatch):
    async def fake_fetch(sql, *a):
        return []
    monkeypatch.setattr(db, "fetch", fake_fetch)
    assert (await client.get("/api/tasks")).status_code == 401
    assert (await client.get("/api/tasks", headers={"Authorization": "Bearer wrong"})).status_code == 401
    r = await client.get("/api/tasks", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200 and r.json() == []


async def test_unsubscribe_roundtrip(client, monkeypatch):
    calls: list[tuple] = []

    async def fetchrow(sql, *a):
        if "from contacts" in sql:
            return {"id": "c1", "company_id": "k1"}
        if "from companies" in sql:
            return {"domain": "example.com"}
        return None

    async def execute(sql, *a):
        calls.append(("execute", sql.split()[0], a))
        return "OK"

    async def suppress(email, reason, domain=None):
        calls.append(("suppress", email, reason, domain))

    async def set_status(cid, status, **f):
        calls.append(("status", cid, status))

    async def bump(col, by=1, day=None):
        calls.append(("bump", col))

    monkeypatch.setattr(db, "fetchrow", fetchrow)
    monkeypatch.setattr(db, "execute", execute)
    monkeypatch.setattr(db, "suppress", suppress)
    monkeypatch.setattr(db, "set_company_status", set_status)
    monkeypatch.setattr(db, "bump", bump)

    token = unsubscribe.make_token("Owner@Example.com", TOKEN)
    r = await client.get(f"/u/{token}")
    assert r.status_code == 200 and "unsubscribed" in r.text.lower()
    assert ("suppress", "owner@example.com", "unsubscribe", "example.com") in calls
    assert ("status", "k1", "unsubscribed") in calls and ("bump", "unsubscribes") in calls
    assert (await client.get("/u/not-a-token")).status_code == 400


async def test_webhooks_refuse_without_secret_or_signature(client):
    assert (await client.post("/webhooks/resend", content=b"{}")).status_code == 503
    assert (await client.post("/webhooks/calcom", content=b"{}")).status_code == 503
    assert (await client.post("/webhooks/stripe", content=b"{}")).status_code == 503
    assert (await client.post("/webhooks/telegram", json={})).status_code == 401
    assert (await client.post("/webhooks/telegram", json={}, headers={"X-Telegram-Bot-Api-Secret-Token": "nope"})).status_code == 401


async def test_telegram_button_resolves_task(client, monkeypatch):
    seen = {}

    async def resolve(task_id, option_key, note=None, by="telegram"):
        seen.update(task_id=task_id, key=option_key, by=by)
        return {"ok": True}

    async def answer(cb_id, text=""):
        seen["answer"] = text
        return True

    monkeypatch.setattr("app.agents.tasks.resolve", resolve)
    monkeypatch.setattr("app.services.telegram.answer_callback", answer)
    upd = {"callback_query": {"id": "cb1", "data": "t:abc-123:approve_all", "from": {"username": "founder"}, "message": {"chat": {"id": 42}}}}
    r = await client.post("/webhooks/telegram", json=upd, headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"})
    assert r.status_code == 200
    assert seen["task_id"] == "abc-123" and seen["key"] == "approve_all" and seen["by"] == "telegram:founder" and seen["answer"] == "Done"


async def test_telegram_reply_to_meeting_alert_becomes_note(client, monkeypatch):
    seen = {}

    async def fetchrow(sql, *a):
        if "from meetings" in sql:
            return {"id": "m1"}
        return None

    async def on_meeting_note(meeting_id, note, by="telegram"):
        seen.update(meeting_id=meeting_id, note=note)
        return {"deal_id": "d1"}

    async def send(text, **k):
        seen["sent"] = text
        return 1

    monkeypatch.setattr(db, "fetchrow", fetchrow)
    monkeypatch.setattr("app.agents.closer.on_meeting_note", on_meeting_note)
    monkeypatch.setattr("app.services.telegram.send_message", send)
    upd = {"message": {"chat": {"id": 42}, "text": "Voice Agent Pro, GBP 2500 + 450/mo, 50% advance", "reply_to_message": {"message_id": 777}}}
    r = await client.post("/webhooks/telegram", json=upd, headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"})
    assert r.status_code == 200
    assert seen["meeting_id"] == "m1" and "Voice Agent" in seen["note"] and "Proposal flow" in seen["sent"]


async def test_telegram_ignores_other_chats(client, monkeypatch):
    async def send(text, **k):
        raise AssertionError("must not reply to foreign chats")
    monkeypatch.setattr("app.services.telegram.send_message", send)
    upd = {"message": {"chat": {"id": 999}, "text": "/pause"}}
    r = await client.post("/webhooks/telegram", json=upd, headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"})
    assert r.status_code == 200
