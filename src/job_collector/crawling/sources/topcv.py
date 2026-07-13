from __future__ import annotations

import re
import unicodedata
from html import unescape
from urllib.parse import quote, urljoin, urlparse

from job_collector.crawling.html import extract_hrefs, extract_json_ld, iter_json_ld_dicts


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

    def listing_urls(self, keyword: str, pages: int) -> list[str]:
        slug = _keyword_slug(keyword)
        base = self._listing_urls.get(slug, f"{self.base_url}/tim-viec-lam-{slug}")
        return [base if page == 1 else f"{base}?page={page}" for page in range(1, pages + 1)]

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
        match = re.search(r"/(\d+)\.html$", urlparse(url).path)
        return f"topcv_{match.group(1)}" if match else "topcv_unknown"


def normalize_job_url(href: str) -> str | None:
    return TopCVSource().normalize_job_url(href)


def extract_job_urls(html: str) -> list[str]:
    return TopCVSource().extract_job_urls(html)
