"""Get a feed's text from a local file or an HTTP(S) URL.

HTTP sources get a timeout on every attempt and retries with exponential backoff for
failures that can fix themselves (timeouts, connection errors, 429, 5xx). Other
4xx answers are not retried: waiting won't fix a wrong URL or a revoked token.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable

import httpx

from .logs import log

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MAX_BYTES = 20 * 1024 * 1024
logger = logging.getLogger("catalog_ingest.fetch")


class FetchError(Exception):
    pass


def backoff(attempt: int, retry_after: str | None = None) -> float:
    if retry_after and retry_after.strip().isdigit():
        return min(float(retry_after), 30.0)
    return min(0.5 * 2 ** attempt, 30.0)


def fetch_text(location: str, *, base_dir: Path, timeout_s: float = 15, retries: int = 3,
               client: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep,
               source: str = "") -> str:
    if not location.startswith(("http://", "https://")):
        path = Path(location) if Path(location).is_absolute() else base_dir / location
        try:
            return path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            raise FetchError(f"file not found: {path}") from None
        except UnicodeDecodeError as e:
            raise FetchError(f"file is not UTF-8 text: {e}") from None

    own = client is None
    client = client or httpx.Client(follow_redirects=True)
    last = ""
    try:
        for attempt in range(retries + 1):
            wait_hint = None
            try:
                resp = client.get(location, timeout=httpx.Timeout(timeout_s, connect=min(5.0, timeout_s)))
            except httpx.TimeoutException:
                last = f"timed out after {timeout_s:g}s"
            except httpx.TransportError as e:
                last = f"connection error: {type(e).__name__}"
            else:
                if resp.status_code == 200:
                    if len(resp.content) > MAX_BYTES:
                        raise FetchError(f"feed is larger than {MAX_BYTES // (1024 * 1024)} MB")
                    return resp.text
                if resp.status_code not in RETRYABLE_STATUS:
                    raise FetchError(f"HTTP {resp.status_code} from partner (not retried)")
                last = f"HTTP {resp.status_code}"
                wait_hint = resp.headers.get("retry-after")
            if attempt < retries:
                delay = backoff(attempt, wait_hint)
                log(logger, logging.WARNING, "fetch_retry", source=source, attempt=attempt + 1, error=last, wait_s=delay)
                sleep(delay)
        raise FetchError(f"gave up after {retries + 1} attempts: {last}")
    finally:
        if own:
            client.close()
