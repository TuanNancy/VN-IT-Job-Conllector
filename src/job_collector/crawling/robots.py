from __future__ import annotations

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

    def allows(self, url: str, timeout: int) -> bool:
        if self._unavailable:
            return False
        if self._parser is None:
            try:
                response = self._fetch(self._robots_url, timeout)
            except RuntimeError:
                self._unavailable = True
                return False
            if response.status is not None and response.status >= 400:
                self._unavailable = True
                return False
            parser = robotparser.RobotFileParser(self._robots_url)
            parser.parse(response.html.splitlines())
            self._parser = parser
        return self._parser.can_fetch(self._user_agent, url)
