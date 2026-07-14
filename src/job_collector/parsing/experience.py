from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ExperienceNormalization:
    raw: str | None
    minimum: int | float | None
    maximum: int | float | None
    parse_status: str


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _normalized_text(value: str) -> str:
    text = unicodedata.normalize("NFD", value.casefold())
    text = "".join(character for character in text if unicodedata.category(character) != "Mn")
    text = text.replace("đ", "d").replace("–", "-").replace("—", "-")
    return _clean_text(text)


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str) and re.fullmatch(r"\d+(?:[.,]\d+)?", value.strip()):
        number = float(value.replace(",", "."))
    else:
        return None
    if number < 0:
        return None
    return int(number) if number.is_integer() else number


def _structured_experience(value: dict[str, Any]) -> ExperienceNormalization | None:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
    months = _number(value.get("monthsOfExperience"))
    if months is not None:
        years = months / 12
        years = int(years) if years.is_integer() else years
        return ExperienceNormalization(raw, years, years, "numeric_single")
    years = _number(value.get("yearsOfExperience"))
    if years is not None:
        return ExperienceNormalization(raw, years, years, "numeric_single")

    quantitative = value.get("value") if isinstance(value.get("value"), dict) else value
    unit = quantitative.get("unitText") if isinstance(quantitative, dict) else None
    if not isinstance(quantitative, dict) or not isinstance(unit, str):
        return None
    unit = _normalized_text(unit)
    factor = 1 if unit in {"year", "years", "nam"} else 1 / 12 if unit in {"month", "months", "thang"} else None
    if factor is None:
        return ExperienceNormalization(raw, None, None, "unknown")
    minimum = _number(quantitative.get("minValue"))
    maximum = _number(quantitative.get("maxValue"))
    fixed = _number(quantitative.get("value"))
    if fixed is not None:
        minimum = maximum = fixed
    if minimum is None and maximum is None:
        return ExperienceNormalization(raw, None, None, "unknown")
    if minimum is not None:
        minimum *= factor
        minimum = int(minimum) if float(minimum).is_integer() else minimum
    if maximum is not None:
        maximum *= factor
        maximum = int(maximum) if float(maximum).is_integer() else maximum
    if minimum is not None and maximum is not None and minimum > maximum:
        return ExperienceNormalization(raw, None, None, "invalid")
    if minimum is None or maximum is None:
        return ExperienceNormalization(raw, minimum, maximum, "numeric_minimum" if minimum is not None else "numeric_maximum")
    return ExperienceNormalization(raw, minimum, maximum, "numeric_range" if minimum != maximum else "numeric_single")


def normalize_experience(value: Any) -> ExperienceNormalization:
    if value is None:
        return ExperienceNormalization(None, None, None, "missing")
    if isinstance(value, dict):
        structured = _structured_experience(value)
        if structured is not None:
            return structured
        return ExperienceNormalization(json.dumps(value, ensure_ascii=False, sort_keys=True), None, None, "unknown")
    if not isinstance(value, str) or not _clean_text(value):
        return ExperienceNormalization(None, None, None, "missing")

    raw = _clean_text(value)
    normalized = _normalized_text(raw)
    if re.search(r"\b(no experience required|khong yeu cau kinh nghiem)\b", normalized):
        return ExperienceNormalization(raw, 0, 0, "numeric_single")
    if re.search(r"(?:\bmore than\b|\blon hon\b|[<>])\s*\d", normalized):
        return ExperienceNormalization(raw, None, None, "ambiguous")

    unit = r"(?:years?|nam|months?|thang)"
    range_match = re.search(rf"\b(\d+(?:[.,]\d+)?)\s*(?:-|to|den|~)\s*(\d+(?:[.,]\d+)?)\s*({unit})\b", normalized)
    if range_match:
        minimum = _number(range_match.group(1))
        maximum = _number(range_match.group(2))
        factor = 1 / 12 if range_match.group(3) in {"month", "months", "thang"} else 1
        if minimum is None or maximum is None or minimum > maximum:
            return ExperienceNormalization(raw, None, None, "invalid")
        minimum *= factor
        maximum *= factor
        minimum = int(minimum) if float(minimum).is_integer() else minimum
        maximum = int(maximum) if float(maximum).is_integer() else maximum
        return ExperienceNormalization(raw, minimum, maximum, "numeric_range" if minimum != maximum else "numeric_single")

    open_match = re.search(rf"\b(\d+(?:[.,]\d+)?)\s*\+\s*({unit})\b", normalized)
    minimum_match = re.search(rf"\b(?:at least|minimum|from|tu)\s*(\d+(?:[.,]\d+)?)\s*({unit})\b", normalized)
    maximum_match = re.search(rf"\b(?:up to|maximum|toi da)\s*(\d+(?:[.,]\d+)?)\s*({unit})\b", normalized)
    match = open_match or minimum_match or maximum_match
    if match:
        number = _number(match.group(1))
        factor = 1 / 12 if match.group(2) in {"month", "months", "thang"} else 1
        if number is None:
            return ExperienceNormalization(raw, None, None, "invalid")
        number *= factor
        number = int(number) if float(number).is_integer() else number
        if maximum_match:
            return ExperienceNormalization(raw, None, number, "numeric_maximum")
        return ExperienceNormalization(raw, number, None, "numeric_minimum")

    singles = re.findall(rf"\b(\d+(?:[.,]\d+)?)\s*({unit})\b", normalized)
    if len(singles) == 1:
        number = _number(singles[0][0])
        factor = 1 / 12 if singles[0][1] in {"month", "months", "thang"} else 1
        if number is None:
            return ExperienceNormalization(raw, None, None, "invalid")
        number *= factor
        number = int(number) if float(number).is_integer() else number
        return ExperienceNormalization(raw, number, number, "numeric_single")
    if len(singles) > 1:
        return ExperienceNormalization(raw, None, None, "ambiguous")
    return ExperienceNormalization(raw, None, None, "unknown")
