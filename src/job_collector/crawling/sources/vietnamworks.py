from __future__ import annotations

import re
from html import unescape
from urllib.parse import urljoin, urlparse

from job_collector.crawling.html import extract_hrefs, extract_json_ld, iter_json_ld_dicts


class VietnamWorksSource:
    """Public VietnamWorks IT-category listing and public job-detail URLs only."""

    name = "vietnamworks"
    base_url = "https://www.vietnamworks.com"
    default_keywords = ("it-category",)
    _it_listing_url = "https://www.vietnamworks.com/viec-lam?g=5"

    def listing_urls(self, keyword: str, pages: int) -> list[str]:
        return [
            self._it_listing_url if page == 1 else f"{self._it_listing_url}&page={page}"
            for page in range(1, pages + 1)
        ]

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

    def extract_job_urls(self, html: str) -> list[str]:
        urls: list[str] = []
        seen: set[str] = set()
        for candidate in iter_json_ld_dicts(extract_json_ld(html)):
            for item in candidate.get("itemListElement", []):
                if not isinstance(item, dict):
                    continue
                item_url = item.get("url")
                if not isinstance(item_url, str) and isinstance(item.get("item"), dict):
                    item_url = item["item"].get("url")
                if isinstance(item_url, str):
                    url = self.normalize_job_url(item_url)
                    if url and url not in seen:
                        seen.add(url)
                        urls.append(url)
        for href in extract_hrefs(html):
            url = self.normalize_job_url(href)
            if url and url not in seen:
                seen.add(url)
                urls.append(url)
        return urls

    def is_detail_page(self, url: str, html: str) -> bool:
        return self.normalize_job_url(url) is not None and ("JobPosting" in html or "<h1" in html.casefold())

    def job_id(self, url: str) -> str:
        match = re.search(r"-(\d+)-jv$", urlparse(url).path)
        return f"vietnamworks_{match.group(1)}" if match else "vietnamworks_unknown"


def normalize_job_url(href: str) -> str | None:
    return VietnamWorksSource().normalize_job_url(href)


def extract_job_urls(html: str) -> list[str]:
    return VietnamWorksSource().extract_job_urls(html)
