"""Agent run wrapper: timing, run log, error alerting, single-flight per agent."""
from __future__ import annotations

import asyncio
import logging
import time
import traceback
from typing import Any, Awaitable, Callable

from .. import db

log = logging.getLogger("agents")
_locks: dict[str, asyncio.Lock] = {}


def _lock(name: str) -> asyncio.Lock:
    if name not in _locks:
        _locks[name] = asyncio.Lock()
    return _locks[name]


async def run_agent(name: str, fn: Callable[..., Awaitable[dict[str, Any]]], *args: Any, alert_on_error: bool = True, **kwargs: Any) -> dict[str, Any]:
    """Run an agent body once. Skips if the same agent is already running in this process."""
    lk = _lock(name)
    if lk.locked():
        log.info("agent %s already running, skip", name)
        return {"skipped": True}
    async with lk:
        run_id = await db.start_run(name)
        t0 = time.time()
        try:
            stats = await fn(*args, **kwargs) or {}
            stats["seconds"] = round(time.time() - t0, 1)
            await db.finish_run(run_id, "ok", stats)
            log.info("agent %s ok %s", name, stats)
            return stats
        except Exception as e:  # noqa: BLE001 - agents must never take the scheduler down
            err = f"{type(e).__name__}: {e}"
            log.error("agent %s failed: %s\n%s", name, err, traceback.format_exc())
            await db.finish_run(run_id, "error", {"seconds": round(time.time() - t0, 1)}, err[:2000])
            if alert_on_error:
                try:
                    from ..services import telegram
                    await telegram.send_message(f"⚠️ <b>{name}</b> agent failed\n<code>{telegram.html_escape(err[:500])}</code>")
                except Exception:  # noqa: BLE001
                    pass
            return {"error": err}


async def paused() -> bool:
    return bool(await db.get_setting("paused", False))


async def review_mode() -> bool:
    return bool(await db.get_setting("review_mode", True))
