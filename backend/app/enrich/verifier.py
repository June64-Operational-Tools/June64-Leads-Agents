"""Email deliverability checks: syntax → MX → SMTP RCPT probe (with catch-all detection) → Hunter fallback."""
from __future__ import annotations

import asyncio
import logging
import random
import string
from dataclasses import dataclass

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx

from app.config import Settings, get_settings
from app.sources._http import make_client, request
from app.utils.text import EMAIL_RE

logger = logging.getLogger("enrich.verifier")

VALID, RISKY, CATCH_ALL, INVALID, UNKNOWN = "valid", "risky", "catch_all", "invalid", "unknown"
HELO_HOST = "verify.june64.com"
MAIL_FROM = "verify@june64.uk"
SMTP_PORT = 25
HUNTER_VERIFIER_URL = "https://api.hunter.io/v2/email-verifier"
_HUNTER_STATUS_MAP = {"deliverable": VALID, "risky": RISKY, "undeliverable": INVALID, "accept_all": CATCH_ALL}


@dataclass
class VerifyResult:
    status: str  # valid | risky | catch_all | invalid | unknown
    reason: str


def _syntax_ok(email: str) -> bool:
    return bool(email) and EMAIL_RE.fullmatch(email.strip()) is not None and ".." not in email


async def _resolve_mx(domain: str, timeout: float) -> list[str]:
    """MX hosts sorted by preference; falls back to the A record host. Empty list means the domain can't receive mail."""
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = timeout
    resolver.timeout = timeout
    try:
        answer = await resolver.resolve(domain, "MX")
        records = sorted((r.preference, str(r.exchange).rstrip(".")) for r in answer)
        return [host for _, host in records if host]
    except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        pass
    except dns.resolver.NXDOMAIN:
        return []
    try:
        await resolver.resolve(domain, "A")
        return [domain]
    except dns.exception.DNSException:
        return []


async def _smtp_cmd(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, cmd: str | None) -> int:
    if cmd is not None:
        writer.write((cmd + "\r\n").encode())
        await writer.drain()
    code = 0
    while True:
        line = await reader.readline()
        if not line:
            raise ConnectionError("smtp connection closed")
        text = line.decode(errors="replace")
        if len(text) >= 3 and text[:3].isdigit():
            code = int(text[:3])
        if len(text) < 4 or text[3] != "-":
            return code


def _random_mailbox(domain: str) -> str:
    local = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return f"{local}@{domain}"


async def _smtp_probe(mx_host: str, email: str, timeout: float) -> VerifyResult:
    """Talk SMTP to ``mx_host`` and ask whether it accepts ``email``; also probe a random mailbox for catch-all."""
    domain = email.rsplit("@", 1)[1]
    try:
        async with asyncio.timeout(timeout):
            reader, writer = await asyncio.open_connection(mx_host, SMTP_PORT)
    except (OSError, asyncio.TimeoutError) as exc:
        logger.info("smtp connect to %s failed (%s) - port 25 probably blocked", mx_host, type(exc).__name__)
        return VerifyResult(UNKNOWN, "smtp blocked")

    try:
        async with asyncio.timeout(timeout):
            if await _smtp_cmd(reader, writer, None) != 220:
                return VerifyResult(UNKNOWN, "smtp greeting refused")
            if await _smtp_cmd(reader, writer, f"EHLO {HELO_HOST}") != 250:
                if await _smtp_cmd(reader, writer, f"HELO {HELO_HOST}") != 250:
                    return VerifyResult(UNKNOWN, "helo refused")
            if await _smtp_cmd(reader, writer, f"MAIL FROM:<{MAIL_FROM}>") != 250:
                return VerifyResult(RISKY, "mail from refused")
            code = await _smtp_cmd(reader, writer, f"RCPT TO:<{email}>")
            if code in (550, 551, 553):
                return VerifyResult(INVALID, f"rcpt rejected {code}")
            if code != 250:
                return VerifyResult(RISKY, f"rcpt temporary {code}")
            random_code = await _smtp_cmd(reader, writer, f"RCPT TO:<{_random_mailbox(domain)}>")
            if random_code == 250:
                return VerifyResult(CATCH_ALL, "server accepts any mailbox")
            return VerifyResult(VALID, "rcpt accepted")
    except (OSError, asyncio.TimeoutError, ConnectionError, ValueError) as exc:
        logger.info("smtp probe error with %s: %s", mx_host, exc)
        return VerifyResult(RISKY, f"smtp error: {type(exc).__name__}")
    finally:
        try:
            writer.write(b"QUIT\r\n")
            await writer.drain()
        except Exception:  # noqa: BLE001 - best effort goodbye
            pass
        writer.close()


async def verify_email(email: str, timeout: float = 8.0) -> VerifyResult:
    """Syntax check, MX lookup and SMTP RCPT probe within ``timeout`` seconds.

    Returns 'unknown' with reason 'smtp blocked' when port 25 is unreachable (common on PaaS hosts); callers should
    treat unknown as "send if MX exists".
    """
    email = (email or "").strip().lower()
    if not _syntax_ok(email):
        return VerifyResult(INVALID, "bad syntax")
    domain = email.rsplit("@", 1)[1]
    try:
        async with asyncio.timeout(timeout):
            mx_hosts = await _resolve_mx(domain, timeout)
    except (asyncio.TimeoutError, dns.exception.DNSException) as exc:
        logger.info("mx lookup for %s failed: %s", domain, type(exc).__name__)
        return VerifyResult(UNKNOWN, "dns timeout")
    if not mx_hosts:
        return VerifyResult(INVALID, "no mx")
    return await _smtp_probe(mx_hosts[0], email, timeout)


async def verify_with_hunter(email: str, settings: Settings | None = None, client: httpx.AsyncClient | None = None) -> VerifyResult:
    """Hunter email-verifier fallback; returns 'unknown' when no key is configured or the call fails."""
    settings = settings or get_settings()
    if not settings.hunter_api_key:
        return VerifyResult(UNKNOWN, "hunter not configured")
    own_client = client is None
    client = client or make_client()
    try:
        resp = await request(client, "GET", HUNTER_VERIFIER_URL, params={"email": email, "api_key": settings.hunter_api_key})
        data = resp.json().get("data") or {}
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("hunter verifier failed for %s: %s", email, exc)
        return VerifyResult(UNKNOWN, "hunter error")
    finally:
        if own_client:
            await client.aclose()
    hunter_status = str(data.get("status") or data.get("result") or "").lower()
    status = _HUNTER_STATUS_MAP.get(hunter_status, UNKNOWN)
    return VerifyResult(status, f"hunter: {hunter_status or 'no status'}")


async def verify(email: str, timeout: float = 8.0, settings: Settings | None = None) -> VerifyResult:
    """SMTP-based verification first; when the outcome is unknown or risky and Hunter is configured, ask Hunter."""
    result = await verify_email(email, timeout=timeout)
    if result.status not in (UNKNOWN, RISKY):
        return result
    settings = settings or get_settings()
    if not settings.hunter_api_key:
        return result
    hunter = await verify_with_hunter(email, settings=settings)
    return hunter if hunter.status != UNKNOWN else result
