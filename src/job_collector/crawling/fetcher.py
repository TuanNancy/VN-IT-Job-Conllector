from __future__ import annotations

from dataclasses import dataclass


DEFAULT_USER_AGENT = "VietnamITJobCollector/0.1 (+public-market-research; respectful-crawl)"


@dataclass(frozen=True)
class FetchResponse:
    url: str
    html: str
    status: int | None
    content_type: str | None = None
    fetcher: str = "scrapling-fetcher"


class ScraplingFetcher:
    """Thin wrapper around Scrapling's normal HTTP Fetcher, without stealth features."""

    def __init__(self, user_agent: str = DEFAULT_USER_AGENT) -> None:
        self.user_agent = user_agent

    def fetch(self, url: str, timeout: int) -> FetchResponse:
        try:
            from scrapling.fetchers import Fetcher
        except ImportError as error:
            raise RuntimeError('Scrapling fetchers are unavailable. Install "scrapling[fetchers]" first.') from error

        try:
            page = Fetcher.get(url, timeout=timeout, headers={"User-Agent": self.user_agent})
        except Exception as error:
            raise RuntimeError(f"Scrapling fetch failed for {url}: {error}") from error

        body = getattr(page, "body", None)
        if isinstance(body, bytes):
            encoding = getattr(page, "encoding", None) or "utf-8"
            html = body.decode(encoding, errors="replace")
        else:
            html_content = getattr(page, "html_content", None)
            html = str(html_content if html_content is not None else page)

        status = getattr(page, "status", None) or getattr(page, "status_code", None)
        final_url = str(getattr(page, "url", None) or url)
        headers = getattr(page, "headers", None)
        content_type = None
        if headers is not None and hasattr(headers, "get"):
            content_type = headers.get("content-type") or headers.get("Content-Type")
        return FetchResponse(
            url=final_url,
            html=html,
            status=status,
            content_type=str(content_type) if content_type is not None else None,
        )
