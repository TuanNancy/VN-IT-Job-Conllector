from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from job_collector.crawling.html import (
    AnchorMetadata,
    extract_anchors,
    extract_data_url_titles,
    extract_json_ld,
    iter_json_ld_dicts,
)
from job_collector.scope import normalize_title


@dataclass(frozen=True)
class ListingCandidate:
    url: str
    title: str | None


@dataclass(frozen=True)
class Discovery:
    url: str
    listing_url: str
    listing_title: str | None
    keyword: str
    page: int


def _clean_title(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    title = re.sub(r"\s+", " ", value).strip()
    return title or None


def _structured_item_url_and_title(item: dict[str, Any]) -> tuple[str | None, str | None]:
    nested = item.get("item")
    nested_item = nested if isinstance(nested, dict) else {}
    url = item.get("url") or nested_item.get("url")
    title = item.get("name") or item.get("title") or nested_item.get("name") or nested_item.get("title")
    return url if isinstance(url, str) else None, _clean_title(title)


def listing_candidates_from_html(
    html: str,
    normalize_url: Callable[[str], str | None],
) -> list[ListingCandidate]:
    candidates: dict[str, ListingCandidate] = {}

    def add_candidate(href: str, title: str | None) -> None:
        url = normalize_url(href)
        if not url:
            return
        existing = candidates.get(url)
        if existing is None or (existing.title is None and title is not None):
            candidates[url] = ListingCandidate(url=url, title=title)

    for document in iter_json_ld_dicts(extract_json_ld(html)):
        elements = document.get("itemListElement")
        if not isinstance(elements, list):
            continue
        for item in elements:
            if isinstance(item, dict):
                href, title = _structured_item_url_and_title(item)
                if href:
                    add_candidate(href, title)

    for href, title in extract_data_url_titles(html):
        add_candidate(href, _clean_title(title))

    for href, title in extract_anchors(html):
        add_candidate(href, _clean_title(title))

    return list(candidates.values())


def is_next_listing_anchor(anchor: AnchorMetadata, expected_page: int) -> bool:
    if anchor.rel and "next" in anchor.rel.casefold().split():
        return True
    labels = [anchor.aria_label, anchor.title, anchor.text]
    for label in labels:
        normalized = normalize_title(label)
        if normalized in {"next", "next page", "trang tiep theo", "trang sau", "sau"}:
            return True
    return anchor.text.strip() == str(expected_page)


class SourceAdapter(Protocol):
    name: str
    base_url: str
    default_keywords: tuple[str, ...]

    def initial_listing_url(self, keyword: str) -> str: ...

    def next_listing_url(self, current_url: str, html: str) -> str | None: ...

    def normalize_job_url(self, href: str) -> str | None: ...

    def extract_listing_candidates(self, html: str) -> list[ListingCandidate]: ...

    def job_id(self, url: str) -> str: ...
