from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from job_collector.scope import normalize_title


_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
_NUMBER_PATTERN = re.compile(r"^\d+(?:\.\d+)?$")
_GROUPED_NUMBER_PATTERN = re.compile(r"^\d{1,3}(?:[,.]\d{3})+$")
_SOURCE_NUMBER_PATTERN = r"(?:\d{1,3}(?:[,.]\d{3})+|\d+)"
_PERIODS = {
    "hour": "hourly",
    "hourly": "hourly",
    "day": "daily",
    "daily": "daily",
    "month": "monthly",
    "monthly": "monthly",
    "year": "yearly",
    "yearly": "yearly",
}
_NEGOTIABLE_TERMS = ("negotiable", "thuong luong", "thoa thuan")


@dataclass(frozen=True)
class SalaryNormalization:
    raw: str | None
    minimum: int | float | None
    maximum: int | float | None
    currency: str | None
    period: str | None
    parse_status: str
    representation: str


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    return cleaned or None


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        if not math.isfinite(value) or value <= 0:
            return None
        return int(value) if value.is_integer() else value
    if isinstance(value, str) and _NUMBER_PATTERN.fullmatch(value.strip()):
        numeric = float(value) if "." in value else int(value)
        return _number(numeric)
    return None


def _currency(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().upper()
    return normalized if _CURRENCY_PATTERN.fullmatch(normalized) else None


def _period(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = re.sub(r"\s+", " ", value).strip().casefold()
    return _PERIODS.get(normalized)


def _format_number(value: int | float) -> str:
    return str(value) if isinstance(value, int) else format(value, "g")


def _raw_from_jsonld(
    minimum: int | float | None,
    maximum: int | float | None,
    currency: str | None,
    unit_text: str | None,
) -> str | None:
    if minimum is None and maximum is None:
        return None
    if minimum is not None and maximum is not None and minimum != maximum:
        raw = f"{_format_number(minimum)} - {_format_number(maximum)}"
    else:
        raw = _format_number(minimum if minimum is not None else maximum)
    if currency:
        raw = f"{raw} {currency}"
    if unit_text:
        raw = f"{raw} / {unit_text}"
    return raw


def _from_jsonld(base_salary: Any) -> SalaryNormalization | None:
    if not isinstance(base_salary, dict):
        return None
    amount = base_salary.get("value")
    currency = _currency(base_salary.get("currency"))
    unit_text: str | None = None
    minimum = maximum = None

    if isinstance(amount, dict):
        unit_text = _clean_text(amount.get("unitText")) or _clean_text(base_salary.get("unitText"))
        minimum = _number(amount.get("minValue"))
        maximum = _number(amount.get("maxValue"))
        fixed = _number(amount.get("value"))
        if fixed is not None:
            minimum = maximum = fixed
    else:
        unit_text = _clean_text(base_salary.get("unitText"))
        fixed = _number(amount)
        if fixed is not None:
            minimum = maximum = fixed

    raw = _raw_from_jsonld(minimum, maximum, currency, unit_text)
    if minimum is None and maximum is None:
        return SalaryNormalization(
            raw=None,
            minimum=None,
            maximum=None,
            currency=currency,
            period=_period(unit_text),
            parse_status="invalid_jsonld",
            representation="unknown",
        )
    if minimum is not None and maximum is not None and minimum > maximum:
        return SalaryNormalization(
            raw=raw,
            minimum=None,
            maximum=None,
            currency=currency,
            period=_period(unit_text),
            parse_status="invalid_jsonld",
            representation="unknown",
        )
    if minimum is None or maximum is None:
        return SalaryNormalization(
            raw=raw,
            minimum=minimum,
            maximum=maximum,
            currency=currency,
            period=_period(unit_text),
            parse_status="numeric_partial",
            representation="numeric_partial",
        )
    is_range = minimum != maximum
    return SalaryNormalization(
        raw=raw,
        minimum=minimum,
        maximum=maximum,
        currency=currency,
        period=_period(unit_text),
        parse_status="numeric_range" if is_range else "numeric_single",
        representation="range" if is_range else "single",
    )


def _from_source_salary(raw: str | None) -> SalaryNormalization:
    if raw is None:
        return SalaryNormalization(None, None, None, None, None, "missing", "unknown")
    normalized = normalize_title(raw)
    currency_match = re.search(r"\b([A-Z]{3})\b", raw.upper())
    currency = _currency(currency_match.group(1)) if currency_match else None
    period = None
    if re.search(r"\b(month|monthly|thang)\b", normalized):
        period = "monthly"
    elif re.search(r"\b(year|yearly|nam)\b", normalized):
        period = "yearly"
    elif re.search(r"\b(hour|hourly)\b", normalized):
        period = "hourly"
    elif re.search(r"\b(day|daily)\b", normalized):
        period = "daily"

    if any(term in normalized for term in _NEGOTIABLE_TERMS):
        return SalaryNormalization(raw, None, None, currency, period, "negotiable", "negotiable")

    def source_number(value: str) -> int | None:
        if _GROUPED_NUMBER_PATTERN.fullmatch(value):
            return int(re.sub(r"[,.]", "", value))
        if value.isdigit():
            return int(value)
        return None

    range_match = re.search(
        rf"(?P<minimum>{_SOURCE_NUMBER_PATTERN})\s*(?:-|to)\s*(?P<maximum>{_SOURCE_NUMBER_PATTERN})",
        raw,
        flags=re.IGNORECASE,
    )
    if currency and period and range_match:
        minimum = source_number(range_match.group("minimum"))
        maximum = source_number(range_match.group("maximum"))
        if minimum is not None and maximum is not None and minimum <= maximum:
            return SalaryNormalization(raw, minimum, maximum, currency, period, "numeric_range", "range")
    if currency and period:
        single_match = re.search(_SOURCE_NUMBER_PATTERN, raw)
        if single_match:
            single = source_number(single_match.group(0))
            if single is not None:
                return SalaryNormalization(raw, single, single, currency, period, "numeric_single", "single")
    return SalaryNormalization(raw, None, None, currency, period, "unknown", "unknown")


def normalize_salary(base_salary: Any, source_salary_raw: Any = None) -> SalaryNormalization:
    jsonld_salary = _from_jsonld(base_salary)
    if jsonld_salary is not None and jsonld_salary.parse_status not in {"invalid_jsonld"}:
        return jsonld_salary
    source_raw = _clean_text(source_salary_raw)
    if source_raw:
        return _from_source_salary(source_raw)
    if jsonld_salary is not None:
        return jsonld_salary
    return _from_source_salary(None)


def is_comparable_salary(record: dict[str, Any]) -> bool:
    return (
        record.get("salary_parse_status") in {"numeric_single", "numeric_range"}
        and isinstance(record.get("salary_min"), (int, float))
        and not isinstance(record.get("salary_min"), bool)
        and isinstance(record.get("salary_max"), (int, float))
        and not isinstance(record.get("salary_max"), bool)
        and isinstance(record.get("salary_currency"), str)
        and isinstance(record.get("salary_period"), str)
    )
