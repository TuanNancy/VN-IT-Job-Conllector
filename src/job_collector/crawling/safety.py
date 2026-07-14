from __future__ import annotations

import random
import re
import time
from datetime import datetime, timezone


CHALLENGE_CONTENT_MARKERS = (
    "verify you are human",
    "checking if the site connection is secure",
    "attention required! | cloudflare",
    "please complete the security check",
    "please solve the captcha",
    "complete the captcha",
)
CHALLENGE_TITLE_MARKERS = (
    *CHALLENGE_CONTENT_MARKERS,
    "access denied",
    "unusual traffic",
    "just a moment",
    "checking your browser",
)

EMAIL_PATTERN = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?84|0)(?:[\s().-]*\d){8,11}(?!\w)")


class BlockedPageError(RuntimeError):
    """Raised when a page looks like a block or challenge rather than content."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_not_blocked(html: str, url: str) -> None:
    lowered = html.casefold()
    if any(marker in lowered for marker in CHALLENGE_CONTENT_MARKERS):
        raise BlockedPageError(f"Possible block or challenge page detected: {url}")
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
    title = title_match.group(1).casefold() if title_match else ""
    if any(marker in title for marker in CHALLENGE_TITLE_MARKERS):
        raise BlockedPageError(f"Possible block or challenge page detected: {url}")


def redact_contact_data(text: str) -> str:
    redacted = EMAIL_PATTERN.sub("[redacted_email]", text)
    return PHONE_PATTERN.sub("[redacted_phone]", redacted)


def sleep_between_requests(delay_min: float, delay_max: float) -> None:
    if delay_min < 0 or delay_max < delay_min:
        raise ValueError("Delay values must be non-negative and delay_max must be at least delay_min")
    time.sleep(random.uniform(delay_min, delay_max))
