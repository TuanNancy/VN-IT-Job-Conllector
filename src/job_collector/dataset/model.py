from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from job_collector.dataset.currency import CurrencyConversionPolicy, load_currency_conversion_policy
from job_collector.parsing.skills import SkillTaxonomy
from job_collector.scope import normalize_title
from job_collector.storage.jsonl import write_csv


MODEL_SCHEMA_VERSION = "v2"
MODEL_AUDIT_FIELDNAMES = ["input_key", "kept_dedupe_key", "action", "reason"]
MODEL_QUALITY_FIELDNAMES = ["metric", "value"]
MODEL_ALLOWED_SOURCES = frozenset({"itviec", "topcv", "vietnamworks"})
MODEL_BASE_FIELDNAMES = [
    "model_schema_version",
    "dedupe_key",
    "source",
    "source_count",
    "url",
    "job_family",
    "seniority",
    "location",
    "experience_min_years",
    "experience_max_years",
    "experience_parse_status",
    "skill_taxonomy_version",
    "skill_parse_status",
    "salary_source_currency",
    "salary_source_period",
    "salary_conversion_status",
    "salary_conversion_rate_vnd_per_usd",
    "salary_conversion_policy_version",
]
MODEL_SALARY_FIELDNAMES = [
    "salary_min_vnd_monthly",
    "salary_max_vnd_monthly",
    "salary_midpoint_vnd_monthly",
    "posted_at",
    "scraped_at",
]


class ModelDatasetError(ValueError):
    """Raised when processed records cannot safely form a model dataset."""


@dataclass(frozen=True)
class ModelDataset:
    records: list[dict[str, Any]]
    dedup_audit: list[dict[str, str]]
    quality: dict[str, int]
    fieldnames: tuple[str, ...] = field(default_factory=tuple)


def _input_key(record: dict[str, Any], index: int) -> str:
    source = record.get("source") if isinstance(record.get("source"), str) else "unknown"
    url = record.get("url") if isinstance(record.get("url"), str) else "missing-url"
    return f"{source}|{url}|{index}"


def _timestamp(value: Any) -> float:
    if not isinstance(value, str):
        return float("-inf")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return float("-inf")


def _completeness(record: dict[str, Any]) -> int:
    fields = (
        "company",
        "title",
        "location",
        "job_family",
        "seniority",
        "experience_min_years",
        "experience_max_years",
        "skill_ids",
        "posted_at",
        "scraped_at",
    )
    return sum(record.get(field) not in (None, "", []) for field in fields)


def _choose_record(candidates: list[tuple[int, dict[str, Any]]]) -> tuple[int, dict[str, Any]]:
    return sorted(
        candidates,
        key=lambda candidate: (
            -_completeness(candidate[1]),
            -_timestamp(candidate[1].get("scraped_at")),
            str(candidate[1].get("source") or ""),
            str(candidate[1].get("url") or ""),
            candidate[0],
        ),
    )[0]


def _calendar_day(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value[:10]).date().isoformat()
    except ValueError:
        return None


def _identity(record: dict[str, Any]) -> tuple[str, str, str, str, str] | None:
    company = normalize_title(record.get("company") if isinstance(record.get("company"), str) else None)
    title = normalize_title(record.get("title") if isinstance(record.get("title"), str) else None)
    location = normalize_title(record.get("location") if isinstance(record.get("location"), str) else None)
    family = record.get("job_family") if isinstance(record.get("job_family"), str) else ""
    posted_at = _calendar_day(record.get("posted_at"))
    if not all((company, title, location, family, posted_at)):
        return None
    return company, title, location, family, posted_at


def _model_dedupe_key(identity: tuple[str, str, str, str, str] | None, url: str) -> str:
    if identity is None:
        return f"url:{url}"
    digest = hashlib.sha256("|".join(identity).encode("utf-8")).hexdigest()[:16]
    return f"cross:{digest}"


def _category(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else "unknown"


def _validate_records(records: list[dict[str, Any]], taxonomy: SkillTaxonomy) -> None:
    required = {
        "scope_status",
        "parse_status",
        "salary_parse_status",
        "salary_currency",
        "salary_period",
        "salary_min",
        "salary_max",
        "skill_taxonomy_version",
        "skill_ids",
    }
    known_skills = {rule.id for rule in taxonomy.rules}
    for index, record in enumerate(records):
        if record.get("source") not in MODEL_ALLOWED_SOURCES:
            continue
        missing = required.difference(record)
        if missing:
            raise ModelDatasetError(f"record {index} is missing required fields: {sorted(missing)}")
        if record.get("skill_taxonomy_version") != taxonomy.version:
            raise ModelDatasetError("processed inputs must use one matching skill taxonomy version")
        skill_ids = record.get("skill_ids")
        if not isinstance(skill_ids, list) or not all(isinstance(skill_id, str) for skill_id in skill_ids):
            raise ModelDatasetError(f"record {index} has invalid skill_ids")
        if not set(skill_ids).issubset(known_skills):
            raise ModelDatasetError(f"record {index} contains skill IDs absent from the configured taxonomy")


def _reason_slug(value: Any, fallback: str) -> str:
    if not isinstance(value, str) or not value.strip():
        return fallback
    slug = re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")
    return slug or fallback


def _exclusion_reason(record: dict[str, Any], conversion_policy: CurrencyConversionPolicy) -> str | None:
    if record.get("source") not in MODEL_ALLOWED_SOURCES:
        return "unsupported_source"
    if record.get("scope_status") != "accepted":
        return f"scope_{_reason_slug(record.get('rejection_reason'), 'not_accepted')}"
    if record.get("parse_status") != "ok":
        return f"parse_{_reason_slug(record.get('parse_status'), 'not_ok')}"
    salary_status = record.get("salary_parse_status")
    if salary_status not in {"numeric_single", "numeric_range"}:
        return f"salary_{_reason_slug(salary_status, 'not_numeric')}"
    if not isinstance(record.get("salary_min"), (int, float)) or isinstance(record.get("salary_min"), bool):
        return "salary_missing_minimum"
    if not isinstance(record.get("salary_max"), (int, float)) or isinstance(record.get("salary_max"), bool):
        return "salary_missing_maximum"
    if record.get("salary_period") != "monthly":
        return f"salary_period_{_reason_slug(record.get('salary_period'), 'unknown')}"
    currency = record.get("salary_currency")
    if currency not in {"VND", "USD"}:
        return f"salary_currency_{_reason_slug(record.get('salary_currency'), 'unknown')}"
    if currency == "USD" and conversion_policy.usd_to_vnd_rate <= 0:
        return "salary_currency_usd_without_rate"
    return None


def _vnd_monthly_salary(
    record: dict[str, Any],
    conversion_policy: CurrencyConversionPolicy,
) -> tuple[int | float, int | float, str, int | None, str | None]:
    minimum = record["salary_min"]
    maximum = record["salary_max"]
    if record.get("salary_currency") == "VND":
        return minimum, maximum, "native_vnd", None, None
    rate = conversion_policy.usd_to_vnd_rate
    converted_minimum = minimum * rate
    converted_maximum = maximum * rate
    if isinstance(converted_minimum, float) and converted_minimum.is_integer():
        converted_minimum = int(converted_minimum)
    if isinstance(converted_maximum, float) and converted_maximum.is_integer():
        converted_maximum = int(converted_maximum)
    return converted_minimum, converted_maximum, "fixed_usd_to_vnd", rate, conversion_policy.version


def _model_record(
    record: dict[str, Any],
    taxonomy: SkillTaxonomy,
    dedupe_key: str,
    source_count: int,
    conversion_policy: CurrencyConversionPolicy,
) -> dict[str, Any]:
    minimum, maximum, conversion_status, conversion_rate, conversion_version = _vnd_monthly_salary(record, conversion_policy)
    midpoint = (minimum + maximum) / 2
    if isinstance(midpoint, float) and midpoint.is_integer():
        midpoint = int(midpoint)
    skills = set(record["skill_ids"])
    model_record: dict[str, Any] = {
        "model_schema_version": MODEL_SCHEMA_VERSION,
        "dedupe_key": dedupe_key,
        "source": record.get("source"),
        "source_count": source_count,
        "url": record.get("url"),
        "job_family": _category(record.get("job_family")),
        "seniority": _category(record.get("seniority")),
        "location": _category(record.get("location")),
        "experience_min_years": record.get("experience_min_years"),
        "experience_max_years": record.get("experience_max_years"),
        "experience_parse_status": record.get("experience_parse_status"),
        "skill_taxonomy_version": taxonomy.version,
        "skill_parse_status": record.get("skill_parse_status"),
        "salary_source_currency": record.get("salary_currency"),
        "salary_source_period": record.get("salary_period"),
        "salary_conversion_status": conversion_status,
        "salary_conversion_rate_vnd_per_usd": conversion_rate,
        "salary_conversion_policy_version": conversion_version,
        "salary_min_vnd_monthly": minimum,
        "salary_max_vnd_monthly": maximum,
        "salary_midpoint_vnd_monthly": midpoint,
        "posted_at": _calendar_day(record.get("posted_at")),
        "scraped_at": record.get("scraped_at"),
    }
    for rule in taxonomy.rules:
        model_record[f"skill_{rule.id}"] = int(rule.id in skills)
    return model_record


def _model_fieldnames(taxonomy: SkillTaxonomy) -> tuple[str, ...]:
    return tuple(MODEL_BASE_FIELDNAMES + [f"skill_{rule.id}" for rule in taxonomy.rules] + MODEL_SALARY_FIELDNAMES)


def build_model_dataset(
    records: list[dict[str, Any]],
    taxonomy: SkillTaxonomy,
    conversion_policy: CurrencyConversionPolicy | None = None,
) -> ModelDataset:
    _validate_records(records, taxonomy)
    policy = conversion_policy or load_currency_conversion_policy()
    audit: list[dict[str, str]] = []
    exclusion_counts: Counter[str] = Counter()
    eligible: list[tuple[int, dict[str, Any]]] = []
    for index, record in enumerate(records):
        reason = _exclusion_reason(record, policy)
        if reason is None:
            eligible.append((index, record))
            continue
        exclusion_counts[reason] += 1
        audit.append(
            {
                "input_key": _input_key(record, index),
                "kept_dedupe_key": "",
                "action": "excluded",
                "reason": reason,
            }
        )
    quality = {
        "model_candidates": len(records),
        "model_eligible": len(eligible),
        "model_excluded": len(records) - len(eligible),
        "exact_url_duplicates": 0,
        "cross_source_duplicates": 0,
        "model_rows": 0,
    }
    quality.update({f"excluded_{reason}": count for reason, count in sorted(exclusion_counts.items())})

    by_url: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for index, record in eligible:
        url = record.get("url")
        if not isinstance(url, str) or not url:
            raise ModelDatasetError(f"eligible record {index} has no canonical URL")
        by_url.setdefault(url, []).append((index, record))

    exact_kept: list[tuple[int, dict[str, Any]]] = []
    for url, group in by_url.items():
        chosen = _choose_record(group)
        exact_kept.append(chosen)
        for candidate in group:
            if candidate == chosen:
                continue
            quality["exact_url_duplicates"] += 1
            audit.append(
                {
                    "input_key": _input_key(candidate[1], candidate[0]),
                    "kept_dedupe_key": f"url:{url}",
                    "action": "deduplicated",
                    "reason": "exact_url",
                }
            )

    identity_groups: dict[tuple[str, str, str, str, str], list[tuple[int, dict[str, Any]]]] = {}
    for candidate in exact_kept:
        identity = _identity(candidate[1])
        if identity is not None:
            identity_groups.setdefault(identity, []).append(candidate)

    consumed: set[int] = set()
    assembled: list[tuple[tuple[int, dict[str, Any]], str, int]] = []
    for identity, group in identity_groups.items():
        sources = [record.get("source") for _, record in group]
        if len(group) < 2 or len(set(sources)) != len(group):
            continue
        chosen = _choose_record(group)
        dedupe_key = _model_dedupe_key(identity, str(chosen[1]["url"]))
        assembled.append((chosen, dedupe_key, len(group)))
        for candidate in group:
            consumed.add(candidate[0])
            if candidate == chosen:
                continue
            quality["cross_source_duplicates"] += 1
            audit.append(
                {
                    "input_key": _input_key(candidate[1], candidate[0]),
                    "kept_dedupe_key": dedupe_key,
                    "action": "deduplicated",
                    "reason": "strict_cross_source_identity",
                }
            )

    for candidate in exact_kept:
        if candidate[0] not in consumed:
            assembled.append((candidate, _model_dedupe_key(None, str(candidate[1]["url"])), 1))

    model_records: list[dict[str, Any]] = []
    for (index, record), dedupe_key, source_count in assembled:
        model_records.append(_model_record(record, taxonomy, dedupe_key, source_count, policy))
        audit.append(
            {
                "input_key": _input_key(record, index),
                "kept_dedupe_key": dedupe_key,
                "action": "kept",
                "reason": "eligible",
            }
        )
    model_records.sort(key=lambda record: str(record["dedupe_key"]))
    quality["model_rows"] = len(model_records)
    quality["model_native_vnd"] = sum(record["salary_conversion_status"] == "native_vnd" for record in model_records)
    quality["model_converted_usd"] = sum(record["salary_conversion_status"] == "fixed_usd_to_vnd" for record in model_records)
    return ModelDataset(
        records=model_records,
        dedup_audit=audit,
        quality=quality,
        fieldnames=_model_fieldnames(taxonomy),
    )


def write_model_dataset(dataset: ModelDataset, data_dir: Path, run_id: str) -> tuple[Path, Path, Path]:
    model_path = data_dir / "model" / f"{run_id}_model.csv"
    audit_path = data_dir / "reports" / f"{run_id}_model_dedup.csv"
    quality_path = data_dir / "reports" / f"{run_id}_model_quality.csv"
    fieldnames = list(dataset.fieldnames) or (list(dataset.records[0]) if dataset.records else MODEL_BASE_FIELDNAMES)
    write_csv(model_path, dataset.records, fieldnames)
    write_csv(audit_path, dataset.dedup_audit, MODEL_AUDIT_FIELDNAMES)
    write_csv(
        quality_path,
        [{"metric": metric, "value": value} for metric, value in dataset.quality.items()],
        MODEL_QUALITY_FIELDNAMES,
    )
    return model_path, audit_path, quality_path
