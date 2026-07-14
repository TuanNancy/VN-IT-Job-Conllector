from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from job_collector.parsing.salary import is_comparable_salary
from job_collector.storage.jsonl import write_csv


QUALITY_FIELDNAMES = ["metric", "dimension", "dimension_value", "value"]


def _row(metric: str, value: int | float, dimension: str = "", dimension_value: str = "") -> dict[str, Any]:
    return {
        "metric": metric,
        "dimension": dimension,
        "dimension_value": dimension_value,
        "value": value,
    }


def _has_salary(record: dict[str, Any]) -> bool:
    return bool(record.get("salary_raw"))


def _has_numeric_salary(record: dict[str, Any]) -> bool:
    return record.get("salary_parse_status") in {"numeric_single", "numeric_range", "numeric_partial"}


def _dimension_value(record: dict[str, Any], dimension: str) -> str:
    value = record.get(dimension)
    return value.strip() if isinstance(value, str) and value.strip() else "unknown"


def _experience_numeric(record: dict[str, Any]) -> bool:
    return record.get("experience_parse_status") in {
        "numeric_single",
        "numeric_range",
        "numeric_minimum",
        "numeric_maximum",
    }


def build_quality_rows(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = list(records)
    urls = [record.get("url") for record in rows if isinstance(record.get("url"), str)]
    quality_rows = [
        _row("records", len(rows)),
        _row("unique_urls", len(set(urls))),
        _row("duplicate_urls", len(urls) - len(set(urls))),
        _row("parse_ok", sum(record.get("parse_status") == "ok" for record in rows)),
        _row("missing_title", sum(not record.get("title") for record in rows)),
        _row("missing_company", sum(not record.get("company") for record in rows)),
        _row("missing_description", sum(not record.get("description") for record in rows)),
        _row("salary_present", sum(_has_salary(record) for record in rows)),
        _row("salary_missing", sum(not _has_salary(record) for record in rows)),
        _row("salary_numeric", sum(_has_numeric_salary(record) for record in rows)),
        _row("salary_numeric_missing", sum(not _has_numeric_salary(record) for record in rows)),
        _row("salary_range", sum(record.get("salary_parse_status") == "numeric_range" for record in rows)),
        _row("salary_negotiable", sum(record.get("salary_parse_status") == "negotiable" for record in rows)),
        _row("salary_known_currency", sum(bool(record.get("salary_currency")) for record in rows)),
        _row("salary_known_period", sum(bool(record.get("salary_period")) for record in rows)),
        _row("salary_comparable", sum(is_comparable_salary(record) for record in rows)),
        _row("skills_present", sum(bool(record.get("skills")) for record in rows)),
        _row("skills_matched", sum(record.get("skill_parse_status") == "matched" for record in rows)),
        _row("skills_unmatched", sum(record.get("skill_parse_status") == "unmatched" for record in rows)),
        _row("skills_missing", sum(record.get("skill_parse_status") == "missing" for record in rows)),
        _row("experience_present", sum(bool(record.get("experience_raw")) for record in rows)),
        _row("experience_missing", sum(record.get("experience_parse_status") == "missing" for record in rows)),
        _row("experience_numeric", sum(_experience_numeric(record) for record in rows)),
        _row("experience_range", sum(record.get("experience_parse_status") == "numeric_range" for record in rows)),
        _row("experience_minimum_only", sum(record.get("experience_parse_status") == "numeric_minimum" for record in rows)),
        _row("experience_maximum_only", sum(record.get("experience_parse_status") == "numeric_maximum" for record in rows)),
        _row("experience_unknown", sum(record.get("experience_parse_status") == "unknown" for record in rows)),
        _row("experience_invalid", sum(record.get("experience_parse_status") == "invalid" for record in rows)),
        _row("experience_ambiguous", sum(record.get("experience_parse_status") == "ambiguous" for record in rows)),
    ]

    for dimension in ("job_family", "seniority", "location", "salary_representation"):
        values = sorted({_dimension_value(record, dimension) for record in rows})
        for value in values:
            group = [record for record in rows if _dimension_value(record, dimension) == value]
            quality_rows.extend(
                [
                    _row("salary_present", sum(_has_salary(record) for record in group), dimension, value),
                    _row("salary_missing", sum(not _has_salary(record) for record in group), dimension, value),
                    _row("salary_numeric", sum(_has_numeric_salary(record) for record in group), dimension, value),
                    _row("salary_numeric_missing", sum(not _has_numeric_salary(record) for record in group), dimension, value),
                    _row("salary_comparable", sum(is_comparable_salary(record) for record in group), dimension, value),
                ]
            )

    comparable_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in rows:
        if is_comparable_salary(record):
            key = (record["salary_currency"], record["salary_period"])
            comparable_groups.setdefault(key, []).append(record)
    for (currency, period), group in sorted(comparable_groups.items()):
        group_name = f"{currency}:{period}"
        quality_rows.append(_row("salary_min", min(record["salary_min"] for record in group), "salary_comparable_group", group_name))
        quality_rows.append(_row("salary_max", max(record["salary_max"] for record in group), "salary_comparable_group", group_name))
    return quality_rows


def write_quality_report(records: Iterable[dict[str, Any]], path: Path) -> Path:
    write_csv(path, build_quality_rows(records), QUALITY_FIELDNAMES)
    return path
