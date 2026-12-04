"""All network access goes through here (infra §2.5).

Retries only timeouts, connection errors, 429 and 5xx, with exponential backoff and full jitter;
never other 4xx. Follows redirects (the nflverse release URL answers 302). Sends If-None-Match /
If-Modified-Since so an unchanged file costs a 304. Never raises: a failure comes back as a
result with ``status == "failed"`` so the caller can fall back to the last good data.
"""

from __future__ import annotations

import logging
import random
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from . import config

log = logging.getLogger(__name__)


@dataclass
class FetchResult:
    status: str  # ok | not_modified | failed
    body: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    error: str | None = None


def fetch_text(
    url: str,
    etag: str | None = None,
    last_modified: str | None = None,
    attempts: int = config.HTTP_ATTEMPTS,
    timeout: float = config.HTTP_TIMEOUT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    opener: Callable[..., object] | None = None,
) -> FetchResult:
    headers = {"User-Agent": config.USER_AGENT, "Accept": "text/csv,*/*"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    open_url = opener or urllib.request.urlopen
    error = "no attempt made"
    for attempt in range(attempts):
        if attempt:
            delay = random.uniform(0, 2 ** (attempt - 1))  # full jitter: ~1s, 2s, 4s, 8s ceilings
            sleep(delay)
        try:
            req = urllib.request.Request(url, headers=headers)
            with open_url(req, timeout=timeout) as resp:  # type: ignore[operator]
                body = resp.read().decode("utf-8")
                return FetchResult(
                    "ok", body=body, etag=resp.headers.get("ETag"),
                    last_modified=resp.headers.get("Last-Modified"),
                )
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return FetchResult("not_modified", etag=etag, last_modified=last_modified)
            error = f"HTTP {exc.code}"
            if exc.code != 429 and exc.code < 500:
                break  # a 4xx other than 429 will not get better by retrying
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            if retry_after and retry_after.isdigit():
                sleep(min(float(retry_after), 30.0))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            error = f"{type(exc).__name__}: {getattr(exc, 'reason', exc)}"
        log.warning("fetch %s failed (attempt %d/%d): %s", url, attempt + 1, attempts, error)
    return FetchResult("failed", error=f"{error} after {attempt + 1} attempt(s)")
