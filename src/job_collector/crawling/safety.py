from __future__ import annotations

import random
import time
from datetime import datetime, timezone


BLOCK_MARKERS = (
    "access denied",
    "verify you are human",
    "unusual traffic",
    "checking if the site connection is secure",
    "attention required! | cloudflare",
    "please complete the security check",
    "please solve the captcha",
    "complete the captcha",
    "cf-chl",
    "turnstile",
)


class BlockedPageError(RuntimeError):
    """Raised when a page looks like a block or challenge rather than content."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_not_blocked(html: str, url: str) -> None:
    lowered = html.casefold()
    if any(marker in lowered for marker in BLOCK_MARKERS):
        raise BlockedPageError(f"Possible block or challenge page detected: {url}")


def sleep_between_requests(delay_min: float, delay_max: float) -> None:
    if delay_min < 0 or delay_max < delay_min:
        raise ValueError("Delay values must be non-negative and delay_max must be at least delay_min")
    time.sleep(random.uniform(delay_min, delay_max))
