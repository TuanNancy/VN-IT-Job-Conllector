from __future__ import annotations

import re
from html import unescape
from urllib.parse import parse_qs, urljoin, urlparse

from job_collector.crawling.html import extract_anchor_metadata
from job_collector.crawling.sources.base import ListingCandidate, is_next_listing_anchor, listing_candidates_from_html


class VietnamWorksSource:
    """Public VietnamWorks IT-category listing and public job-detail URLs only."""

    name = "vietnamworks"
    base_url = "https://www.vietnamworks.com"
    default_keywords = ("it-category",)
    _it_listing_url = "https://www.vietnamworks.com/viec-lam?g=5"

    def initial_listing_url(self, keyword: str) -> str:
        return self._it_listing_url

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
            query = parse_qs(candidate.query)
            if candidate.scheme != "https" or candidate.netloc not in {"vietnamworks.com", "www.vietnamworks.com"}:
                continue
            if candidate.path != "/viec-lam" or query.get("g") != ["5"]:
                continue
            if _listing_page(candidate) != expected_page:
                continue
            return f"https://www.vietnamworks.com/viec-lam?g=5&page={expected_page}"
        return None

    def normalize_job_url(self, href: str) -> str | None:
        href = unescape(href.strip())
        if not href or href.startswith(("#", "mailto:", "tel:")):
            return None
        parsed = urlparse(urljoin(self.base_url, href))
        if parsed.netloc not in {"vietnamworks.com", "www.vietnamworks.com"}:
            return None
        if not re.search(r"/[^/]+-(\d+)-jv$", parsed.path):
            return None
        return f"https://www.vietnamworks.com{parsed.path}"

    def extract_listing_candidates(self, html: str) -> list[ListingCandidate]:
        return listing_candidates_from_html(html, self.normalize_job_url)

    def job_id(self, url: str) -> str:
        match = re.search(r"-(\d+)-jv$", urlparse(url).path)
        return f"vietnamworks_{match.group(1)}" if match else "vietnamworks_unknown"


def _listing_page(parsed: object) -> int | None:
    if not hasattr(parsed, "query"):
        return None
    query = parse_qs(parsed.query)
    values = query.get("page", ["1"])
    if query.get("g") != ["5"] or len(values) != 1 or not values[0].isdigit():
        return None
    page = int(values[0])
    return page if page >= 1 else None


def normalize_job_url(href: str) -> str | None:
    return VietnamWorksSource().normalize_job_url(href)


def extract_listing_candidates(html: str) -> list[ListingCandidate]:
    return VietnamWorksSource().extract_listing_candidates(html)
