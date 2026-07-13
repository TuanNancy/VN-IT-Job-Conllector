from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from collections.abc import Iterator
from typing import Any


class _DocumentExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.text_parts: list[str] = []
        self._json_ld_depth = 0
        self._json_ld_parts: list[str] = []
        self.json_ld_blocks: list[Any] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href"):
            self.hrefs.append(attributes["href"] or "")
        if tag in {"script", "style", "noscript", "svg"}:
            self._ignored_depth += 1
        if tag == "script" and (attributes.get("type") or "").casefold() == "application/ld+json":
            self._json_ld_depth += 1
            self._json_ld_parts = []

    def handle_endtag(self, tag: str) -> None:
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


def extract_hrefs(html: str) -> list[str]:
    parser = _DocumentExtractor()
    parser.feed(html)
    return parser.hrefs


def extract_json_ld(html: str) -> list[Any]:
    parser = _DocumentExtractor()
    parser.feed(html)
    return parser.json_ld_blocks


def extract_visible_text(html: str) -> str:
    parser = _DocumentExtractor()
    parser.feed(html)
    return "\n".join(parser.text_parts)


def iter_json_ld_dicts(blocks: list[Any]) -> Iterator[dict[str, Any]]:
    stack = list(blocks)
    while stack:
        candidate = stack.pop()
        if not isinstance(candidate, dict):
            continue
        yield candidate
        graph = candidate.get("@graph")
        if isinstance(graph, list):
            stack.extend(graph)
