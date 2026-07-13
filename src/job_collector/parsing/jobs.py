from __future__ import annotations

import re
from collections.abc import Iterable
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from job_collector.storage.jsonl import read_jsonl, write_csv, write_jsonl


CLEAN_FIELDNAMES = [
    "source",
    "url",
    "job_id",
    "title",
    "company",
    "location",
    "salary_raw",
    "salary_currency",
    "skills",
    "experience_raw",
    "description",
    "scraped_at",
    "parse_status",
    "posted_at",
    "valid_through",
    "employment_type",
]


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        cleaned = re.sub(r"\s+", " ", data).strip()
        if cleaned:
            self.parts.append(cleaned)


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned or None


def _strip_html(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parser = _TextExtractor()
    parser.feed(value)
    return _clean_text(" ".join(parser.parts))


def _iter_dicts(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, list):
        for item in value:
            yield from _iter_dicts(item)
    elif isinstance(value, dict):
        yield value
        graph = value.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                yield from _iter_dicts(item)


def _job_posting(blocks: Any) -> dict[str, Any] | None:
    for candidate in _iter_dicts(blocks):
        item_type = candidate.get("@type")
        if item_type == "JobPosting" or (isinstance(item_type, list) and "JobPosting" in item_type):
            return candidate
    return None


def _organization_name(value: Any) -> str | None:
    if isinstance(value, dict):
        return _clean_text(value.get("name"))
    return _clean_text(value)


def _location(value: Any) -> str | None:
    locations = value if isinstance(value, list) else [value]
    parts: list[str] = []
    for location in locations:
        if not isinstance(location, dict):
            continue
        address = location.get("address")
        if isinstance(address, dict):
            candidate = _clean_text(address.get("addressLocality")) or _clean_text(address.get("addressRegion"))
            if candidate:
                parts.append(candidate)
    return ", ".join(dict.fromkeys(parts)) or None


def _skills(value: Any) -> list[str]:
    if isinstance(value, list):
        return [item for item in (_clean_text(item) for item in value) if item]
    if isinstance(value, str):
        return [part.strip() for part in re.split(r"[,;]", value) if part.strip()]
    return []


def _salary_raw(value: Any) -> tuple[str | None, str | None]:
    if not isinstance(value, dict):
        return None, None
    currency = _clean_text(value.get("currency"))
    amount = value.get("value")
    if isinstance(amount, dict):
        minimum = amount.get("minValue")
        maximum = amount.get("maxValue")
        raw = " - ".join(str(item) for item in [minimum, maximum] if item is not None)
    else:
        raw = str(amount) if amount is not None else ""
    return _clean_text(raw), currency


def parse_raw_record(record: dict[str, Any]) -> dict[str, Any]:
    job = _job_posting(record.get("json_ld", []))
    if job is None:
        return {
            "source": record.get("source"),
            "url": record.get("url"),
            "job_id": record.get("job_id"),
            "scraped_at": record.get("scraped_at"),
            "parse_status": "missing_jobposting_jsonld",
        }

    salary_raw, salary_currency = _salary_raw(job.get("baseSalary"))
    return {
        "source": record.get("source"),
        "url": record.get("url"),
        "job_id": record.get("job_id"),
        "title": _clean_text(job.get("title")),
        "company": _organization_name(job.get("hiringOrganization")),
        "location": _location(job.get("jobLocation")),
        "salary_raw": salary_raw,
        "salary_currency": salary_currency,
        "skills": _skills(job.get("skills")),
        "experience_raw": _clean_text(job.get("experienceRequirements")),
        "description": _strip_html(job.get("description")),
        "scraped_at": record.get("scraped_at"),
        "parse_status": "ok",
        "posted_at": _clean_text(job.get("datePosted")),
        "valid_through": _clean_text(job.get("validThrough")),
        "employment_type": _clean_text(job.get("employmentType")),
    }


def parse_raw_jsonl(input_path: Path) -> list[dict[str, Any]]:
    return [parse_raw_record(record) for record in read_jsonl(input_path)]


def write_processed(records: list[dict[str, Any]], output_base: Path) -> tuple[Path, Path]:
    jsonl_path = output_base.with_suffix(".jsonl")
    csv_path = output_base.with_suffix(".csv")
    normalized = [{field: record.get(field) for field in CLEAN_FIELDNAMES} for record in records]
    write_jsonl(jsonl_path, normalized)
    write_csv(csv_path, normalized, CLEAN_FIELDNAMES)
    return jsonl_path, csv_path
