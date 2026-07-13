from __future__ import annotations

import re
from html import unescape
from urllib.parse import quote_plus, urljoin, urlparse

from job_collector.crawling.html import extract_hrefs, extract_json_ld, iter_json_ld_dicts


class ITviecSource:
    name = "itviec"
    base_url = "https://itviec.com"
    default_keywords = ("python", "java", "frontend", "backend", "react", "nodejs", "devops", "data", "tester")

    def listing_urls(self, keyword: str, pages: int) -> list[str]:
        encoded = quote_plus(keyword)
        return [f"{self.base_url}/it-jobs/{encoded}?page={page}" for page in range(1, pages + 1)]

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
        if not re.search(r"-\d{4}$", slug):
            return None
        return f"https://itviec.com{parsed.path.rstrip('/')}"

    def extract_job_urls(self, html: str) -> list[str]:
        urls: list[str] = []
        seen: set[str] = set()
        for candidate in iter_json_ld_dicts(extract_json_ld(html)):
            if candidate.get("@type") != "ItemList":
                continue
            for item in candidate.get("itemListElement", []):
                if isinstance(item, dict) and isinstance(item.get("url"), str):
                    url = self.normalize_job_url(item["url"])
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
        return self.normalize_job_url(url) is not None and (
            "JobPosting" in html or ("<h1" in html.casefold() and "itviec" in html.casefold())
        )

    def job_id(self, url: str) -> str:
        slug = urlparse(url).path.rstrip("/").split("/")[-1]
        return f"itviec_{slug}"


def normalize_job_url(href: str) -> str | None:
    return ITviecSource().normalize_job_url(href)


def extract_job_urls(html: str) -> list[str]:
    return ITviecSource().extract_job_urls(html)
