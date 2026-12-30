"""Human decisions (Telegram buttons / dashboard) -> actions."""
from __future__ import annotations

import logging
from typing import Any

from .. import db

log = logging.getLogger("agents.tasks")


async def resolve(task_id: Any, option_key: str, note: str | None = None, by: str = "telegram") -> dict[str, Any]:
    t = await db.fetchrow("select * from tasks where id=$1", task_id)
    if not t:
        return {"error": "task not found"}
    if t["status"] != "open":
        return {"error": f"task already {t['status']}"}
    p = t["payload"] or {}
    result: dict[str, Any] = {"ok": True}
    typ = t["type"]
    try:
        if typ == "approve_batch":
            ids = p.get("sequence_ids") or []
            if option_key == "approve_all":
                await db.execute("update sequences set status='approved' where id = any($1::uuid[]) and status='pending_review'", ids)
                result["approved"] = len(ids)
            else:
                await db.execute("update sequences set status='stopped' where id = any($1::uuid[]) and status='pending_review'", ids)
                await db.execute("update companies set status='rejected', judge_reason='Rejected in review' where id in (select company_id from sequences where id = any($1::uuid[]))", ids)
                result["rejected"] = len(ids)
        elif typ == "escalation":
            from . import sdr
            mid = p.get("message_id")
            if option_key == "send_draft" and p.get("draft"):
                await sdr.send_reply(mid, p["draft"], by=by)
            elif option_key == "send_custom" and note:
                await sdr.send_reply(mid, note, by=by)
            elif option_key == "mark_lost":
                await db.set_company_status(p.get("company_id"), "lost")
                await db.execute("update sequences set status='stopped' where company_id=$1", p.get("company_id"))
            await db.execute("update messages set needs_human=false where id=$1", mid)
        elif typ == "proposal_approval":
            from . import closer
            if option_key == "approve":
                await closer.send_proposal(p["deal_id"])
            else:
                await db.execute("update deals set stage='proposal_draft' where id=$1", p["deal_id"])
        elif typ == "unpaid":
            if option_key == "close":
                await db.execute("update deals set stage='lost', loss_reason='no payment' where id=$1", p["deal_id"])
                await db.execute("update companies set status='lost' where id=(select company_id from deals where id=$1)", p["deal_id"])
            elif option_key == "chase":
                await db.execute("update deals set followup_count=1, sent_at=now() where id=$1", p["deal_id"])  # restart the reminder cycle
        elif typ == "sending_paused":
            if option_key == "resume":
                await db.set_setting("paused", False)
        elif typ == "meeting_outcome":
            if option_key == "no_show":
                await db.execute("update meetings set status='no_show' where id=$1", p["meeting_id"])
                await db.execute("update companies set status='replied' where id=(select company_id from meetings where id=$1)", p["meeting_id"])
            elif option_key == "lost":
                await db.execute("update meetings set status='completed' where id=$1", p["meeting_id"])
                await db.execute("update companies set status='lost' where id=(select company_id from meetings where id=$1)", p["meeting_id"])
        elif typ == "info":
            pass
        else:
            log.info("task type %s has no handler, marking done", typ)
    except Exception as e:  # noqa: BLE001
        log.error("task %s resolution failed: %s", task_id, e)
        return {"error": str(e)}
    await db.resolve_task(task_id, {"option": option_key, "note": note, **result}, by)
    try:
        from ..services import telegram
        if t.get("telegram_message_id"):
            await telegram.edit_message(t["telegram_message_id"], f"✔️ {telegram.html_escape(t['title'])}\n<i>{telegram.html_escape(option_key)}{(' — ' + telegram.html_escape(note)) if note else ''}</i>")
    except Exception:  # noqa: BLE001
        pass
    return result
