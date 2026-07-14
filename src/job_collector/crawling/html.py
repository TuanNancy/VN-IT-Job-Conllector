from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from collections.abc import Iterator
from typing import Any


@dataclass(frozen=True)
class AnchorMetadata:
    href: str
    text: str
    rel: str | None
    aria_label: str | None
    title: str | None


class _DocumentExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.anchors: list[tuple[str, str]] = []
        self.anchor_metadata: list[AnchorMetadata] = []
        self.data_url_titles: list[tuple[str, str]] = []
        self.h1s: list[str] = []
        self.text_parts: list[str] = []
        self._json_ld_depth = 0
        self._json_ld_parts: list[str] = []
        self.json_ld_blocks: list[Any] = []
        self._ignored_depth = 0
        self._active_anchor_href: str | None = None
        self._active_anchor_parts: list[str] = []
        self._active_anchor_attributes: dict[str, str | None] = {}
        self._active_data_url: str | None = None
        self._active_data_url_parts: list[str] = []
        self._h1_depth = 0
        self._h1_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href") and not self._ignored_depth:
            self.hrefs.append(attributes["href"] or "")
            self._active_anchor_href = attributes["href"]
            self._active_anchor_parts = []
            self._active_anchor_attributes = {
                "rel": attributes.get("rel"),
                "aria_label": attributes.get("aria-label"),
                "title": attributes.get("title"),
            }
        if (
            tag == "h3"
            and attributes.get("data-url")
            and "jobtitle" in (attributes.get("data-search--job-selection-target") or "").casefold()
            and not self._ignored_depth
        ):
            self._active_data_url = attributes["data-url"]
            self._active_data_url_parts = []
        if tag == "h1" and not self._ignored_depth:
            self._h1_depth += 1
            if self._h1_depth == 1:
                self._h1_parts = []
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored_depth += 1
        if tag == "script" and (attributes.get("type") or "").casefold() == "application/ld+json":
            self._json_ld_depth += 1
            self._json_ld_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._active_anchor_href is not None:
            text = " ".join(self._active_anchor_parts)
            self.anchors.append((self._active_anchor_href, text))
            self.anchor_metadata.append(
                AnchorMetadata(
                    href=self._active_anchor_href,
                    text=text,
                    rel=self._active_anchor_attributes["rel"],
                    aria_label=self._active_anchor_attributes["aria_label"],
                    title=self._active_anchor_attributes["title"],
                )
            )
            self._active_anchor_href = None
            self._active_anchor_parts = []
            self._active_anchor_attributes = {}
        if tag == "h3" and self._active_data_url is not None:
            title = " ".join(self._active_data_url_parts)
            if title:
                self.data_url_titles.append((self._active_data_url, title))
            self._active_data_url = None
            self._active_data_url_parts = []
        if tag == "h1" and self._h1_depth:
            self._h1_depth -= 1
            if self._h1_depth == 0:
                title = " ".join(self._h1_parts)
                if title:
                    self.h1s.append(title)
                self._h1_parts = []
        if tag == "script" and self._json_ld_depth:
            self._json_ld_depth -= 1
            raw = "".join(self._json_ld_parts).strip()
            if raw:
                try:
                    self.json_ld_blocks.append(json.loads(raw))
                except json.JSONDecodeError:
                    self.json_ld_blocks.append({"raw": raw})
            self._json_ld_parts = []
        if tag in {"script", "style", "noscript", "svg"} and self._ignored_depth:
            self._ignored_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._json_ld_depth:
            self._json_ld_parts.append(data)
        if not self._ignored_depth:
            cleaned = re.sub(r"\s+", " ", data).strip()
            if cleaned:
                self.text_parts.append(cleaned)
                if self._active_anchor_href is not None:
                    self._active_anchor_parts.append(cleaned)
                if self._active_data_url is not None:
                    self._active_data_url_parts.append(cleaned)
                if self._h1_depth:
                    self._h1_parts.append(cleaned)


def _parse(html: str) -> _DocumentExtractor:
    parser = _DocumentExtractor()
    parser.feed(html)
    parser.close()
    return parser


def extract_hrefs(html: str) -> list[str]:
    return _parse(html).hrefs


def extract_anchors(html: str) -> list[tuple[str, str]]:
    return _parse(html).anchors


def extract_anchor_metadata(html: str) -> list[AnchorMetadata]:
    return _parse(html).anchor_metadata


def extract_data_url_titles(html: str) -> list[tuple[str, str]]:
    return _parse(html).data_url_titles


def extract_first_h1(html: str) -> str | None:
    h1s = _parse(html).h1s
    return h1s[0] if h1s else None


def extract_json_ld(html: str) -> list[Any]:
    return _parse(html).json_ld_blocks


def extract_visible_text(html: str) -> str:
    return "\n".join(_parse(html).text_parts)


def iter_json_ld_dicts(blocks: list[Any]) -> Iterator[dict[str, Any]]:
    stack = list(blocks)
    while stack:
        candidate = stack.pop()
        if isinstance(candidate, list):
            stack.extend(candidate)
            continue
        if not isinstance(candidate, dict):
            continue
        yield candidate
        graph = candidate.get("@graph")
        if isinstance(graph, list):
            stack.extend(graph)
