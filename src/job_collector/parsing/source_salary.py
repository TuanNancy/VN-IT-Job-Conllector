from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any

from job_collector.parsing.salary import SalaryNormalization
from job_collector.scope import normalize_title


_TOPCV_MILLION_RANGE = re.compile(
    r"(?P<minimum>\d+(?:[.,]\d+)?)\s*(?:-|–|—)\s*(?P<maximum>\d+(?:[.,]\d+)?)\s*(?:triệu|tr)\b",
    re.IGNORECASE,
)
_TOPCV_MILLION_SINGLE = re.compile(r"(?P<value>\d+(?:[.,]\d+)?)\s*(?:triệu|tr)\b", re.IGNORECASE)
_TOPCV_AMBIGUOUS_TERMS = ("thuong luong", "negotiable", "tu ", "upto", "up to", "toi ")


class _TopCVSalaryParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._tags: list[str] = []
        self._section_depth: int | None = None
        self._value_depth: int | None = None
        self._value_parts: list[str] = []
        self.value: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        depth = len(self._tags)
        classes = set((dict(attrs).get("class") or "").split())
        self._tags.append(tag)
        if self._section_depth is None and "section-salary" in classes:
            self._section_depth = depth
        elif self._section_depth is not None and self._value_depth is None and "job-detail__info--section-content-value" in classes:
            self._value_depth = depth

    def handle_endtag(self, tag: str) -> None:
        if not self._tags:
            return
        depth = len(self._tags) - 1
        if self._value_depth == depth:
            value = " ".join(self._value_parts).strip()
            if value and self.value is None:
                self.value = value
            self._value_depth = None
            self._value_parts = []
        if self._section_depth == depth:
            self._section_depth = None
        self._tags.pop()

    def handle_data(self, data: str) -> None:
        if self._value_depth is not None:
            cleaned = re.sub(r"\s+", " ", data).strip()
            if cleaned:
                self._value_parts.append(cleaned)


def _topcv_salary_text(html: Any) -> str | None:
    if not isinstance(html, str):
        return None
    parser = _TopCVSalaryParser()
    parser.feed(html)
    parser.close()
    return parser.value


def _million_to_vnd(value: str) -> int | None:
    try:
        amount = float(value.replace(",", "."))
    except ValueError:
        return None
    scaled = amount * 1_000_000
    return int(scaled) if scaled.is_integer() and scaled > 0 else None


def _matches_known_bound(value: int, known: int | float | None) -> bool:
    return known is None or value == known


def topcv_visible_salary(html: Any, jsonld_salary: SalaryNormalization) -> SalaryNormalization | None:
    """Return a verified TopCV salary only when JSON-LD confirms VND/monthly context."""
    if jsonld_salary.currency != "VND" or jsonld_salary.period != "monthly":
        return None

    raw = _topcv_salary_text(html)
    if not raw:
        return None
    normalized = normalize_title(raw)
    if any(term in normalized for term in _TOPCV_AMBIGUOUS_TERMS):
        return None

    range_match = _TOPCV_MILLION_RANGE.search(raw)
    if range_match:
        minimum = _million_to_vnd(range_match.group("minimum"))
        maximum = _million_to_vnd(range_match.group("maximum"))
        if (
            minimum is not None
            and maximum is not None
            and minimum <= maximum
            and _matches_known_bound(minimum, jsonld_salary.minimum)
            and _matches_known_bound(maximum, jsonld_salary.maximum)
        ):
            return SalaryNormalization(raw, minimum, maximum, "VND", "monthly", "numeric_range", "range")
        return None

    single_match = _TOPCV_MILLION_SINGLE.search(raw)
    if not single_match:
        return None
    value = _million_to_vnd(single_match.group("value"))
    if value is None or not _matches_known_bound(value, jsonld_salary.minimum) or not _matches_known_bound(value, jsonld_salary.maximum):
        return None
    return SalaryNormalization(raw, value, value, "VND", "monthly", "numeric_single", "single")
