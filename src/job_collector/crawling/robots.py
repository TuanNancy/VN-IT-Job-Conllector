from __future__ import annotations

import re
from collections.abc import Callable
from urllib import robotparser
from urllib.parse import urljoin

from job_collector.crawling.fetcher import FetchResponse


class RobotsPolicy:
    """Caches robots.txt and denies crawling when it cannot be read safely."""

    def __init__(self, base_url: str, user_agent: str, fetch: Callable[[str, int], FetchResponse]) -> None:
        self._robots_url = urljoin(base_url, "/robots.txt")
        self._user_agent = user_agent
        self._fetch = fetch
        self._parser: robotparser.RobotFileParser | None = None
        self._unavailable = False

    @staticmethod
    def _is_valid_response(response: FetchResponse) -> bool:
        if not isinstance(response.status, int) or isinstance(response.status, bool) or not 200 <= response.status < 300:
            return False
        if not isinstance(response.html, str):
            return False
        robots_text = response.html.lstrip("\ufeff")
        if not robots_text.strip():
            return False

        content_type = (response.content_type or "").split(";", maxsplit=1)[0].strip().casefold()
        if content_type and (not content_type.startswith("text/") or "html" in content_type):
            return False

        body = robots_text.lstrip().casefold()
        if body.startswith("<") or "<html" in body or "<!doctype html" in body:
            return False
        return re.search(r"(?im)^[ \t]*user-agent[ \t]*:[ \t]*[^\s#]+", robots_text) is not None

    def allows(self, url: str, timeout: int) -> bool:
        if self._unavailable:
            return False
        if self._parser is None:
            try:
                response = self._fetch(self._robots_url, timeout)
            except RuntimeError:
                self._unavailable = True
                return False
            if not self._is_valid_response(response):
                self._unavailable = True
                return False
            parser = robotparser.RobotFileParser(self._robots_url)
            parser.parse(response.html.lstrip("\ufeff").splitlines())
            self._parser = parser
        return self._parser.can_fetch(self._user_agent, url)
