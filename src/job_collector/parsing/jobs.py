from __future__ import annotations

import re
from functools import lru_cache
from collections.abc import Iterable
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from job_collector.parsing.experience import normalize_experience
from job_collector.parsing.salary import normalize_salary
from job_collector.parsing.skills import SkillTaxonomy, load_skill_taxonomy
from job_collector.parsing.source_salary import topcv_visible_salary
from job_collector.storage.jsonl import read_jsonl, write_csv, write_jsonl


CLEAN_FIELDNAMES = [
    "source",
    "url",
    "job_id",
    "listing_url",
    "listing_title",
    "detail_title",
    "scope_status",
    "job_family",
    "matched_patterns",
    "rejection_reason",
    "title_scope_version",
    "title",
    "seniority",
    "company",
    "location",
    "salary_raw",
    "salary_min",
    "salary_max",
    "salary_currency",
    "salary_period",
    "salary_parse_status",
    "salary_representation",
    "skills",
    "skill_ids",
    "skill_taxonomy_version",
    "skill_parse_status",
    "experience_raw",
    "experience_min_years",
    "experience_max_years",
    "experience_parse_status",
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


def _seniority(title: str | None) -> str:
    if not title:
        return "unknown"
    normalized = title.casefold()
    if re.search(r"\b(intern|fresher|junior|jr)\b", normalized):
        return "junior"
    if re.search(r"\b(lead|principal|staff)\b", normalized):
        return "lead"
    if re.search(r"\b(senior|sr)\b", normalized):
        return "senior"
    if re.search(r"\b(mid|middle)\b", normalized):
        return "mid"
    return "unknown"


def _raw_metadata(record: dict[str, Any]) -> dict[str, Any]:
    detail_title = _clean_text(record.get("detail_title"))
    return {
        "listing_url": record.get("listing_url") or record.get("discovered_from_url"),
        "listing_title": _clean_text(record.get("listing_title")),
        "detail_title": detail_title,
        "scope_status": record.get("scope_status"),
        "job_family": record.get("job_family"),
        "matched_patterns": record.get("matched_patterns"),
        "rejection_reason": record.get("rejection_reason"),
        "title_scope_version": record.get("title_scope_version"),
        "title": detail_title,
        "seniority": _seniority(detail_title),
    }


@lru_cache(maxsize=1)
def _default_skill_taxonomy() -> SkillTaxonomy:
    return load_skill_taxonomy()


def parse_raw_record(record: dict[str, Any], *, skill_taxonomy: SkillTaxonomy | None = None) -> dict[str, Any]:
    taxonomy = skill_taxonomy or _default_skill_taxonomy()
    metadata = _raw_metadata(record)
    base = {
        "source": record.get("source"),
        "url": record.get("url"),
        "job_id": record.get("job_id"),
        "scraped_at": record.get("scraped_at"),
        **metadata,
    }
    job = _job_posting(record.get("json_ld", []))
    if job is None:
        return {
            **base,
            "skill_ids": [],
            "skill_taxonomy_version": taxonomy.version,
            "skill_parse_status": "missing_jobposting_jsonld",
            "experience_raw": None,
            "experience_min_years": None,
            "experience_max_years": None,
            "experience_parse_status": "missing_jobposting_jsonld",
            "parse_status": "missing_jobposting_jsonld",
        }

    salary = normalize_salary(job.get("baseSalary"), record.get("source_salary_raw"))
    if record.get("source") == "topcv" and salary.parse_status in {"invalid_jsonld", "numeric_partial", "unknown"}:
        salary = topcv_visible_salary(record.get("html"), salary) or salary
    title = metadata["title"] or _clean_text(job.get("title"))
    raw_skills = _skills(job.get("skills"))
    skill_match = taxonomy.match(raw_skills)
    experience = normalize_experience(job.get("experienceRequirements"))
    return {
        **base,
        "title": title,
        "seniority": _seniority(title),
        "company": _organization_name(job.get("hiringOrganization")),
        "location": _location(job.get("jobLocation")),
        "salary_raw": salary.raw,
        "salary_min": salary.minimum,
        "salary_max": salary.maximum,
        "salary_currency": salary.currency,
        "salary_period": salary.period,
        "salary_parse_status": salary.parse_status,
        "salary_representation": salary.representation,
        "skills": raw_skills,
        "skill_ids": list(skill_match.skill_ids),
        "skill_taxonomy_version": taxonomy.version,
        "skill_parse_status": skill_match.parse_status,
        "experience_raw": experience.raw,
        "experience_min_years": experience.minimum,
        "experience_max_years": experience.maximum,
        "experience_parse_status": experience.parse_status,
        "description": _strip_html(job.get("description")),
        "scraped_at": record.get("scraped_at"),
        "parse_status": "ok",
        "posted_at": _clean_text(job.get("datePosted")),
        "valid_through": _clean_text(job.get("validThrough")),
        "employment_type": _clean_text(job.get("employmentType")),
    }


def parse_raw_jsonl(input_path: Path) -> list[dict[str, Any]]:
    taxonomy = _default_skill_taxonomy()
    return [parse_raw_record(record, skill_taxonomy=taxonomy) for record in read_jsonl(input_path)]


def write_processed(records: list[dict[str, Any]], output_base: Path) -> tuple[Path, Path]:
    jsonl_path = output_base.with_suffix(".jsonl")
    csv_path = output_base.with_suffix(".csv")
    normalized = [{field: record.get(field) for field in CLEAN_FIELDNAMES} for record in records]
    write_jsonl(jsonl_path, normalized)
    write_csv(csv_path, normalized, CLEAN_FIELDNAMES)
    return jsonl_path, csv_path
