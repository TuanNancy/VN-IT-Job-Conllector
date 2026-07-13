from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Discovery:
    url: str
    listing_url: str
    keyword: str
    page: int


class SourceAdapter(Protocol):
    name: str
    base_url: str
    default_keywords: tuple[str, ...]

    def listing_urls(self, keyword: str, pages: int) -> list[str]: ...

    def normalize_job_url(self, href: str) -> str | None: ...

    def extract_job_urls(self, html: str) -> list[str]: ...

    def is_detail_page(self, url: str, html: str) -> bool: ...

    def job_id(self, url: str) -> str: ...
