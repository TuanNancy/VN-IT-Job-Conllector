from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from job_collector.storage.jsonl import write_csv


QUALITY_FIELDNAMES = ["metric", "value"]


def build_quality_rows(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = list(records)
    urls = [record.get("url") for record in rows if isinstance(record.get("url"), str)]
    return [
        {"metric": "records", "value": len(rows)},
        {"metric": "unique_urls", "value": len(set(urls))},
        {"metric": "duplicate_urls", "value": len(urls) - len(set(urls))},
        {"metric": "parse_ok", "value": sum(record.get("parse_status") == "ok" for record in rows)},
        {"metric": "missing_title", "value": sum(not record.get("title") for record in rows)},
        {"metric": "missing_company", "value": sum(not record.get("company") for record in rows)},
        {"metric": "missing_description", "value": sum(not record.get("description") for record in rows)},
        {"metric": "numeric_salary_records", "value": sum(bool(record.get("salary_raw")) for record in rows)},
    ]


def write_quality_report(records: Iterable[dict[str, Any]], path: Path) -> Path:
    write_csv(path, build_quality_rows(records), QUALITY_FIELDNAMES)
    return path
