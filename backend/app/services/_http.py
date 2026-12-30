"""Shared httpx + tenacity plumbing for the integration services.

Every outbound call goes through `request()` so that timeouts and the retry policy
(3 attempts on 429 / 5xx / network errors, exponential backoff) are identical everywhere.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx
from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

log = logging.getLogger("services.http")

DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
RETRY_ATTEMPTS = 3


class RetryableHTTPError(Exception):
    """Raised internally for 429 / 5xx responses so tenacity retries them."""

    def __init__(self, response: httpx.Response):
        self.response = response
        super().__init__(f"HTTP {response.status_code} from {response.request.method} {response.request.url}")


def is_retryable(exc: BaseException) -> bool:
    """True for network errors, timeouts and 429/5xx responses."""
    if isinstance(exc, RetryableHTTPError):
        return True
    if isinstance(exc, (httpx.TransportError, httpx.TimeoutException)):
        return True
    return False


def _log_retry(state: RetryCallState) -> None:
    exc = state.outcome.exception() if state.outcome else None
    log.warning("retrying (%s/%s) after %s: %s", state.attempt_number, RETRY_ATTEMPTS, type(exc).__name__, exc)


def retrying() -> AsyncRetrying:
    """Tenacity policy shared by all services: 3 attempts, 1s/2s/4s backoff, reraise."""
    return AsyncRetrying(
        stop=stop_after_attempt(RETRY_ATTEMPTS),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception(is_retryable),
        before_sleep=_log_retry,
        reraise=True,
    )


async def request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json: Any = None,
    params: dict[str, Any] | None = None,
    data: Any = None,
    files: Any = None,
    timeout: httpx.Timeout | float = DEFAULT_TIMEOUT,
) -> httpx.Response:
    """Perform one HTTP request with retries on 429/5xx/network failures.

    Returns the response for any non-retryable status (including 4xx) so callers decide how
    to surface errors. After the final attempt a RetryableHTTPError or httpx error propagates.
    """
    async for attempt in retrying():
        with attempt:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.request(method, url, headers=headers, json=json, params=params, data=data, files=files)
            if resp.status_code == 429 or resp.status_code >= 500:
                raise RetryableHTTPError(resp)
            return resp
    raise RuntimeError("unreachable")  # pragma: no cover
