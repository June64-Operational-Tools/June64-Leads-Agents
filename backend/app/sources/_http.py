"""Shared httpx plumbing for lead sources and enrichment: timeouts, retries, client factory."""
from __future__ import annotations

import logging
from typing import Any

import httpx
from tenacity import AsyncRetrying, RetryCallState, retry_if_exception, stop_after_attempt, wait_exponential

logger = logging.getLogger("sources.http")

DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=30.0, pool=10.0)
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def is_retryable(exc: BaseException) -> bool:
    """True for network errors and 429 / 5xx responses — the cases worth a retry."""
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or code >= 500
    return False


def _log_retry(state: RetryCallState) -> None:
    exc = state.outcome.exception() if state.outcome else None
    logger.warning("retrying request (attempt %s) after %s", state.attempt_number, exc)


def make_client(timeout: httpx.Timeout | float = DEFAULT_TIMEOUT, **kwargs: Any) -> httpx.AsyncClient:
    """Create an AsyncClient with the project-wide default timeout and redirect policy."""
    kwargs.setdefault("follow_redirects", True)
    return httpx.AsyncClient(timeout=timeout, **kwargs)


async def request(client: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
    """Perform an HTTP request with 3 attempts and exponential backoff on 429/5xx/network errors.

    Raises httpx.HTTPStatusError for non-success responses once retries are exhausted (or immediately for 4xx
    other than 429), and httpx.TransportError for persistent network failures.
    """
    retrying = AsyncRetrying(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception(is_retryable),
        before_sleep=_log_retry,
        reraise=True,
    )
    async for attempt in retrying:
        with attempt:
            response = await client.request(method, url, **kwargs)
            response.raise_for_status()
            return response
    raise RuntimeError("unreachable")  # pragma: no cover - AsyncRetrying always returns or raises
