from __future__ import annotations

import re
import unicodedata
from html import unescape
from urllib.parse import parse_qs, quote, urljoin, urlparse

from job_collector.crawling.html import extract_anchor_metadata
from job_collector.crawling.sources.base import ListingCandidate, is_next_listing_anchor, listing_candidates_from_html


def _keyword_slug(keyword: str) -> str:
    text = keyword.replace("Đ", "D").replace("đ", "d")
    text = "".join(char for char in unicodedata.normalize("NFD", text) if unicodedata.category(char) != "Mn")
    text = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    return quote(text or "it")


class TopCVSource:
    name = "topcv"
    base_url = "https://www.topcv.vn"
    default_keywords = ("it", "cong-nghe-thong-tin")
    _listing_urls = {
        "it": "https://www.topcv.vn/tim-viec-lam-it",
        "cong-nghe-thong-tin": "https://www.topcv.vn/tim-viec-lam-cong-nghe-thong-tin-cr257",
    }

    def initial_listing_url(self, keyword: str) -> str:
        slug = _keyword_slug(keyword)
        base = self._listing_urls.get(slug, f"{self.base_url}/tim-viec-lam-{slug}")
        return base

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
            if candidate.scheme != "https" or candidate.netloc not in {"topcv.vn", "www.topcv.vn"}:
                continue
            if candidate.path.rstrip("/") != current.path.rstrip("/"):
                continue
            if _listing_page(candidate) != expected_page:
                continue
            return f"https://www.topcv.vn{candidate.path.rstrip('/')}?page={expected_page}"
        return None

    def normalize_job_url(self, href: str) -> str | None:
        href = unescape(href.strip())
        if not href or href.startswith(("#", "mailto:", "tel:")):
            return None
        parsed = urlparse(urljoin(self.base_url, href))
        if parsed.netloc not in {"topcv.vn", "www.topcv.vn"}:
            return None
        if not re.search(r"^/viec-lam/.+/\d+\.html$", parsed.path):
            return None
        return f"https://www.topcv.vn{parsed.path}"

    def extract_listing_candidates(self, html: str) -> list[ListingCandidate]:
        return listing_candidates_from_html(html, self.normalize_job_url)

    def job_id(self, url: str) -> str:
        match = re.search(r"/(\d+)\.html$", urlparse(url).path)
        return f"topcv_{match.group(1)}" if match else "topcv_unknown"


def _listing_page(parsed: object) -> int | None:
    if not hasattr(parsed, "query"):
        return None
    values = parse_qs(parsed.query).get("page", ["1"])
    if len(values) != 1 or not values[0].isdigit():
        return None
    page = int(values[0])
    return page if page >= 1 else None


def normalize_job_url(href: str) -> str | None:
    return TopCVSource().normalize_job_url(href)


def extract_listing_candidates(html: str) -> list[ListingCandidate]:
    return TopCVSource().extract_listing_candidates(html)
