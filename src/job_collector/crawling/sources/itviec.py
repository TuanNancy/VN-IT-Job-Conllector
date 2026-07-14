from __future__ import annotations

import re
from html import unescape
from urllib.parse import parse_qs, quote_plus, urljoin, urlparse

from job_collector.crawling.html import extract_anchor_metadata
from job_collector.crawling.sources.base import ListingCandidate, is_next_listing_anchor, listing_candidates_from_html


class ITviecSource:
    name = "itviec"
    base_url = "https://itviec.com"
    default_keywords = ("python", "java", "frontend", "backend", "react", "nodejs")

    def initial_listing_url(self, keyword: str) -> str:
        encoded = quote_plus(keyword)
        return f"{self.base_url}/it-jobs/{encoded}?page=1"

    def next_listing_url(self, current_url: str, html: str) -> str | None:
        current = urlparse(current_url)
        current_page = _listing_page(current)
        if current_page is None:
            return None
        expected_page = current_page + 1
        for anchor in extract_anchor_metadata(html):
            if not is_next_listing_anchor(anchor, expected_page):
                continue
            candidate = urlparse(urljoin(current_url, anchor.href))
            if candidate.scheme != "https" or candidate.netloc not in {"itviec.com", "www.itviec.com"}:
                continue
            if candidate.path.rstrip("/") != current.path.rstrip("/"):
                continue
            if _listing_page(candidate) != expected_page:
                continue
            return f"https://itviec.com{candidate.path.rstrip('/')}?page={expected_page}"
        return None

    def normalize_job_url(self, href: str) -> str | None:
        href = unescape(href.strip())
        if not href or href.startswith(("#", "mailto:", "tel:")):
            return None
        parsed = urlparse(urljoin(self.base_url, href))
        if parsed.netloc not in {"itviec.com", "www.itviec.com"}:
            return None
        if not parsed.path.startswith("/it-jobs/") or parsed.path.rstrip("/") == "/it-jobs":
            return None
        slug = parsed.path.rstrip("/").split("/")[-1]
        if not re.search(r"-\d+$", slug):
            return None
        return f"https://itviec.com{parsed.path.rstrip('/')}"

    def extract_listing_candidates(self, html: str) -> list[ListingCandidate]:
        return listing_candidates_from_html(html, self.normalize_job_url)

    def job_id(self, url: str) -> str:
        slug = urlparse(url).path.rstrip("/").split("/")[-1]
        return f"itviec_{slug}"


def _listing_page(parsed: object) -> int | None:
    if not hasattr(parsed, "query"):
        return None
    values = parse_qs(parsed.query).get("page", ["1"])
    if len(values) != 1 or not values[0].isdigit():
        return None
    page = int(values[0])
    return page if page >= 1 else None


def normalize_job_url(href: str) -> str | None:
    return ITviecSource().normalize_job_url(href)


def extract_listing_candidates(html: str) -> list[ListingCandidate]:
    return ITviecSource().extract_listing_candidates(html)
