from __future__ import annotations

import re
from typing import Any

from job_collector.parsing.experience import ExperienceNormalization, normalize_experience
from job_collector.parsing.salary import SalaryNormalization, normalize_salary
from job_collector.parsing.skills import SkillTaxonomy
from job_collector.scope import ScopeDecision, TitleScopeMatcher, normalize_title


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned or None


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        if value < 0:
            return None
        return int(value) if value.is_integer() else value
    return None


def _legacy_skills(value: Any) -> list[str]:
    if isinstance(value, list):
        return [cleaned for item in value if (cleaned := _clean_text(item))]
    if isinstance(value, str):
        return [part.strip() for part in re.split(r"[,;]", value) if part.strip()]
    return []


def _legacy_period(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = normalize_title(value)
    return {
        "month": "monthly",
        "monthly": "monthly",
        "thang": "monthly",
        "year": "yearly",
        "yearly": "yearly",
        "nam": "yearly",
        "hour": "hourly",
        "hourly": "hourly",
        "day": "daily",
        "daily": "daily",
    }.get(normalized)


def _legacy_salary(record: dict[str, Any]) -> SalaryNormalization:
    raw = _clean_text(record.get("salary_raw"))
    minimum = _number(record.get("salary_min"))
    maximum = _number(record.get("salary_max"))
    currency = _clean_text(record.get("salary_currency"))
    currency = currency.upper() if currency and re.fullmatch(r"[A-Za-z]{3}", currency) else None
    period = _legacy_period(record.get("salary_period"))
    if minimum is not None and maximum is not None and minimum > maximum:
        return SalaryNormalization(raw, None, None, currency, period, "invalid_legacy", "unknown")
    if minimum is not None and maximum is not None:
        is_range = minimum != maximum
        return SalaryNormalization(
            raw,
            minimum,
            maximum,
            currency,
            period,
            "numeric_range" if is_range else "numeric_single",
            "range" if is_range else "single",
        )
    if minimum is not None or maximum is not None:
        return SalaryNormalization(raw, minimum, maximum, currency, period, "numeric_partial", "numeric_partial")
    return normalize_salary(None, raw)


def _legacy_experience(record: dict[str, Any]) -> ExperienceNormalization:
    minimum = _number(record.get("experience_min"))
    maximum = _number(record.get("experience_max"))
    raw = _clean_text(record.get("experience_raw"))
    if minimum is not None and maximum is not None and minimum > maximum:
        return ExperienceNormalization(raw, None, None, "invalid")
    if minimum is not None and maximum is not None:
        return ExperienceNormalization(raw, minimum, maximum, "numeric_range" if minimum != maximum else "numeric_single")
    if minimum is not None:
        return ExperienceNormalization(raw, minimum, None, "numeric_minimum")
    if maximum is not None:
        return ExperienceNormalization(raw, None, maximum, "numeric_maximum")
    return normalize_experience(raw)


def _seniority(value: Any, title: str | None) -> str:
    if isinstance(value, str) and value.strip():
        return normalize_title(value)
    normalized = normalize_title(title)
    if re.search(r"\b(intern|fresher|junior|jr)\b", normalized):
        return "junior"
    if re.search(r"\b(lead|principal|staff)\b", normalized):
        return "lead"
    if re.search(r"\b(senior|sr)\b", normalized):
        return "senior"
    if re.search(r"\b(mid|middle)\b", normalized):
        return "mid"
    return "unknown"


def _scope_fields(decision: ScopeDecision) -> dict[str, Any]:
    return {
        "scope_status": decision.scope_status,
        "job_family": decision.job_family,
        "matched_patterns": list(decision.matched_patterns),
        "rejection_reason": decision.rejection_reason,
        "title_scope_version": decision.title_scope_version,
    }


def migrate_legacy_record(
    record: dict[str, Any],
    scope_matcher: TitleScopeMatcher,
    skill_taxonomy: SkillTaxonomy,
) -> dict[str, Any]:
    title = _clean_text(record.get("title"))
    scope = scope_matcher.match(title)
    skills = _legacy_skills(record.get("skills"))
    skill_match = skill_taxonomy.match(skills)
    salary = _legacy_salary(record)
    experience = _legacy_experience(record)
    parse_status = record.get("parse_status") if isinstance(record.get("parse_status"), str) else "ok"
    return {
        "source": record.get("source"),
        "url": record.get("url"),
        "job_id": record.get("job_id"),
        "listing_url": None,
        "listing_title": None,
        "detail_title": title,
        **_scope_fields(scope),
        "title": title,
        "seniority": _seniority(record.get("seniority"), title),
        "company": _clean_text(record.get("company")),
        "location": _clean_text(record.get("location")),
        "salary_raw": salary.raw,
        "salary_min": salary.minimum,
        "salary_max": salary.maximum,
        "salary_currency": salary.currency,
        "salary_period": salary.period,
        "salary_parse_status": salary.parse_status,
        "salary_representation": salary.representation,
        "skills": skills,
        "skill_ids": list(skill_match.skill_ids),
        "skill_taxonomy_version": skill_taxonomy.version,
        "skill_parse_status": skill_match.parse_status,
        "experience_raw": experience.raw,
        "experience_min_years": experience.minimum,
        "experience_max_years": experience.maximum,
        "experience_parse_status": experience.parse_status,
        "description": _clean_text(record.get("description")),
        "scraped_at": record.get("scraped_at"),
        "parse_status": parse_status,
        "posted_at": _clean_text(record.get("posted_at")),
        "valid_through": _clean_text(record.get("valid_through")),
        "employment_type": _clean_text(record.get("employment_type")),
    }


def migrate_legacy_records(
    records: list[dict[str, Any]],
    scope_matcher: TitleScopeMatcher,
    skill_taxonomy: SkillTaxonomy,
) -> list[dict[str, Any]]:
    return [migrate_legacy_record(record, scope_matcher, skill_taxonomy) for record in records]
