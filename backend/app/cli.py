"""Operator CLI.

  python -m app.cli check                 # which integrations are configured, which sources are available
  python -m app.cli migrate               # apply supabase/migrations/*.sql
  python -m app.cli run <agent>           # run one agent once (strategist|scout|researcher|judge|writer|mailer|sdr|closer|manager)
  python -m app.cli telegram-test         # send a hello message to the configured chat
  python -m app.cli set-telegram-webhook  # register PUBLIC_BASE_URL/webhooks/telegram
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys

from . import db
from .config import REPO_DIR, get_settings


def _mask(v: str) -> str:
    return "set" if v else "MISSING"


async def check() -> int:
    s = get_settings()
    rows = [
        ("DATABASE_URL", s.database_url), ("ANTHROPIC_API_KEY", s.anthropic_api_key), ("GEMINI_API_KEY", s.gemini_api_key),
        ("RESEND_API_KEY", s.resend_api_key), ("RESEND_FROM_EMAIL", s.resend_from_email), ("IMAP_USER", s.imap_user),
        ("TELEGRAM_BOT_TOKEN", s.telegram_bot_token), ("TELEGRAM_CHAT_ID", s.telegram_chat_id),
        ("CALCOM_API_KEY", s.calcom_api_key), ("CALCOM_BOOKING_URL", s.calcom_booking_url), ("STRIPE_SECRET_KEY", s.stripe_secret_key),
        ("APOLLO_API_KEY", s.apollo_api_key), ("HUNTER_API_KEY", s.hunter_api_key), ("PROSPEO_API_KEY", s.prospeo_api_key),
        ("SNOV_CLIENT_ID", s.snov_client_id), ("APIFY_TOKEN", s.apify_token), ("GOOGLE_PLACES_API_KEY", s.google_places_api_key),
        ("SERPER_API_KEY", s.serper_api_key), ("TAVILY_API_KEY", s.tavily_api_key), ("COMPANIES_HOUSE_API_KEY", s.companies_house_api_key),
    ]
    print(f"env={s.env} dry_run={s.dry_run} providers={s.provider_order} public_base_url={s.public_base_url}")
    for k, v in rows:
        print(f"  {k:26s} {_mask(v)}")
    from .sources.registry import available_sources
    print("lead sources available:", ", ".join(available_sources()) or "none")
    if s.database_url:
        try:
            await db.connect()
            print("database: ok")
            await db.close()
        except Exception as e:  # noqa: BLE001
            print(f"database: ERROR {type(e).__name__}: {e}")
            return 1
    else:
        print("database: DATABASE_URL missing")
    return 0


async def migrate() -> int:
    await db.connect()
    await db.run_migrations(REPO_DIR / "supabase" / "migrations")
    print("migrations applied")
    await db.close()
    return 0


async def run(agent: str) -> int:
    from . import scheduler
    if agent not in scheduler.AGENTS:
        print(f"unknown agent {agent}; choose from {sorted(scheduler.AGENTS)}")
        return 2
    await db.connect()
    try:
        res = await scheduler.AGENTS[agent]()
        print(json.dumps(res, indent=2, default=str))
    finally:
        await db.close()
    return 0


async def telegram_test() -> int:
    from .services import telegram
    mid = await telegram.send_message("👋 June64 sales agents connected. Send /help for commands.")
    print("sent" if mid else "failed (check TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)")
    return 0 if mid else 1


async def set_telegram_webhook() -> int:
    from .services import telegram
    s = get_settings()
    if not s.public_base_url.startswith("https://"):
        print("PUBLIC_BASE_URL must be https for Telegram webhooks")
        return 1
    ok = await telegram.set_webhook(f"{s.public_base_url.rstrip('/')}/webhooks/telegram", s.telegram_webhook_secret)
    print("webhook set" if ok else "failed")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if not argv:
        print(__doc__)
        return 2
    cmd, *rest = argv
    if cmd == "check":
        return asyncio.run(check())
    if cmd == "migrate":
        return asyncio.run(migrate())
    if cmd == "run" and rest:
        return asyncio.run(run(rest[0]))
    if cmd == "telegram-test":
        return asyncio.run(telegram_test())
    if cmd == "set-telegram-webhook":
        return asyncio.run(set_telegram_webhook())
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
