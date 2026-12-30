"""Telegram Bot API client for founder alerts and approve/reject buttons.

Never raises to callers: missing token/chat or API failures are logged and `None` is returned.
"""
from __future__ import annotations

import html
import hmac
import logging
import uuid
from typing import Any

from ..config import get_settings
from . import _http

log = logging.getLogger("services.telegram")

API_BASE = "https://api.telegram.org"
MAX_MESSAGE_CHARS = 4000  # Telegram hard limit is 4096; leave headroom for markup
MAX_CALLBACK_BYTES = 64

Buttons = list[list[tuple[str, str]]]  # rows of (label, callback_data)


def html_escape(s: Any) -> str:
    """Escape text for Telegram's HTML parse mode (`&`, `<`, `>` only — quotes are fine)."""
    return html.escape(str(s if s is not None else ""), quote=False)


def verify_secret(header_value: str | None, secret: str) -> bool:
    """Constant-time check of the `X-Telegram-Bot-Api-Secret-Token` header against our webhook secret."""
    if not secret or not header_value:
        return False
    return hmac.compare_digest(str(header_value), secret)


def _api_url(method: str) -> str:
    return f"{API_BASE}/bot{get_settings().telegram_bot_token}/{method}"


def _truncate_callback(data: str) -> str:
    raw = data.encode("utf-8")
    if len(raw) <= MAX_CALLBACK_BYTES:
        return data
    log.warning("telegram callback_data truncated: %r", data)
    return raw[:MAX_CALLBACK_BYTES].decode("utf-8", errors="ignore")


def build_inline_keyboard(buttons: Buttons | None) -> dict[str, Any] | None:
    """Convert `[[(label, callback_data), ...], ...]` into an `inline_keyboard` reply markup."""
    if not buttons:
        return None
    rows = []
    for row in buttons:
        rows.append([{"text": str(label), "callback_data": _truncate_callback(str(data))} for label, data in row])
    return {"inline_keyboard": rows}


def split_message(text: str, limit: int = MAX_MESSAGE_CHARS) -> list[str]:
    """Split `text` into chunks of at most `limit` chars, preferring newline then space boundaries."""
    text = text or ""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    rest = text
    while len(rest) > limit:
        cut = rest.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = rest.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        chunks.append(rest)
    return chunks


async def _email_fallback(text: str) -> None:
    """Telegram is optional: when no bot is configured, important alerts go to ALERT_EMAIL_TO instead (decisions live in the dashboard)."""
    s = get_settings()
    if not s.alert_email_to or not (s.resend_api_key or s.dry_run):
        return
    try:
        import re as _re
        from . import resend_client
        plain = _re.sub(r"<[^>]+>", "", html.unescape(text or "")).strip()
        subject = (plain.splitlines() or ["June64 agents"])[0][:90]
        await resend_client.send_email(to=s.alert_email_to, subject=f"[June64 agents] {subject}", text=plain + "\n\nOpen the dashboard to act on this.",
                                       html="<pre style='font-family:sans-serif;white-space:pre-wrap'>" + html.escape(plain) + "</pre><p>Open the dashboard to act on this.</p>",
                                       tags={"kind": "alert"})
    except Exception as exc:  # noqa: BLE001 - alerts must never break an agent
        log.info("alert email fallback skipped: %s", exc)


def _ready(chat_id: str | None = None) -> tuple[bool, str]:
    s = get_settings()
    chat = chat_id or s.telegram_chat_id
    if not s.telegram_bot_token or not chat:
        log.debug("telegram not configured; using dashboard + email alerts")
        return False, ""
    return True, chat


async def _call(method: str, payload: dict[str, Any] | None = None, *, files: Any = None, data: Any = None) -> dict[str, Any] | None:
    """POST a Bot API method; returns the `result` object or None on any failure."""
    s = get_settings()
    if s.dry_run:
        summary = {k: v for k, v in (payload or data or {}).items() if k not in ("text", "caption")}
        summary["text_len"] = len(str((payload or data or {}).get("text") or ""))
        log.info("[dry_run] would call telegram %s %s", method, summary)
        return {"message_id": int(uuid.uuid4().int % 1_000_000), "dry_run": True}
    try:
        if files is not None:
            resp = await _http.request("POST", _api_url(method), data=data, files=files, timeout=60.0)
        else:
            resp = await _http.request("POST", _api_url(method), json=payload)
        body = resp.json() if resp.content else {}
        if resp.status_code >= 400 or not body.get("ok"):
            log.error("telegram %s failed status=%s body=%s", method, resp.status_code, str(body)[:300])
            return None
        return body.get("result") or {}
    except Exception as exc:  # retries exhausted or network
        log.error("telegram %s error: %s", method, exc)
        return None


async def send_message(
    text: str,
    *,
    buttons: Buttons | None = None,
    chat_id: str | None = None,
    parse_mode: str = "HTML",
    disable_preview: bool = True,
) -> int | None:
    """Send a message (split into several if > 4000 chars; buttons attach to the last chunk).

    Returns the `message_id` of the last chunk, or None when not configured / failed.
    """
    ok, chat = _ready(chat_id)
    if not ok:
        await _email_fallback(text)
        return None
    chunks = split_message(text)
    last_id: int | None = None
    for i, chunk in enumerate(chunks):
        payload: dict[str, Any] = {
            "chat_id": chat,
            "text": chunk,
            "parse_mode": parse_mode,
            "link_preview_options": {"is_disabled": disable_preview},
        }
        if i == len(chunks) - 1:
            markup = build_inline_keyboard(buttons)
            if markup:
                payload["reply_markup"] = markup
        result = await _call("sendMessage", payload)
        if result is None:
            return last_id
        last_id = result.get("message_id")
    return last_id


async def edit_message(message_id: int, text: str, buttons: Buttons | None = None, *, chat_id: str | None = None,
                       parse_mode: str = "HTML") -> bool:
    """Edit an existing message's text (and keyboard). Text is truncated to the Telegram limit."""
    ok, chat = _ready(chat_id)
    if not ok:
        return False
    payload: dict[str, Any] = {"chat_id": chat, "message_id": message_id, "text": split_message(text)[0], "parse_mode": parse_mode}
    markup = build_inline_keyboard(buttons)
    payload["reply_markup"] = markup or {"inline_keyboard": []}
    return await _call("editMessageText", payload) is not None


async def answer_callback(callback_query_id: str, text: str = "") -> bool:
    """Acknowledge an inline-button press (stops the client spinner); optional toast text."""
    if not get_settings().telegram_bot_token:
        log.info("telegram not configured; cannot answer callback")
        return False
    payload: dict[str, Any] = {"callback_query_id": callback_query_id}
    if text:
        payload["text"] = text[:200]
    return await _call("answerCallbackQuery", payload) is not None


async def send_document(bytes_: bytes, filename: str, caption: str = "", *, chat_id: str | None = None) -> int | None:
    """Upload a file (PDF etc.) to the chat. Returns message_id or None."""
    ok, chat = _ready(chat_id)
    if not ok:
        return None
    data = {"chat_id": chat, "caption": caption[:1024], "parse_mode": "HTML"}
    files = {"document": (filename, bytes_, "application/octet-stream")}
    result = await _call("sendDocument", data=data, files=files)
    return result.get("message_id") if result else None


async def set_webhook(url: str, secret: str) -> bool:
    """Register the bot webhook URL with a secret token (sent back as X-Telegram-Bot-Api-Secret-Token)."""
    if not get_settings().telegram_bot_token:
        log.info("telegram not configured; cannot set webhook")
        return False
    payload = {"url": url, "secret_token": secret, "allowed_updates": ["message", "callback_query"], "drop_pending_updates": False}
    return await _call("setWebhook", payload) is not None
