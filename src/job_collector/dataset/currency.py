from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


REQUIRED_CONVERSION_POLICY_VERSION = "v1"


class CurrencyConversionPolicyError(ValueError):
    """Raised when the documented fixed currency conversion policy is invalid."""


@dataclass(frozen=True)
class CurrencyConversionPolicy:
    version: str
    usd_to_vnd_rate: int
    source: str
    effective_date: str


def _default_policy_path() -> Path:
    return Path(__file__).resolve().parents[3] / "config" / "salary_conversion.yaml"


def _required_text(raw: dict[str, Any], field: str) -> str:
    value = raw.get(field)
    if not isinstance(value, str) or not value.strip():
        raise CurrencyConversionPolicyError(f"{field} must be a non-empty string")
    return value.strip()


def load_currency_conversion_policy(
    path: Path | None = None,
    *,
    required_version: str = REQUIRED_CONVERSION_POLICY_VERSION,
) -> CurrencyConversionPolicy:
    config_path = path or _default_policy_path()
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except OSError as error:
        raise CurrencyConversionPolicyError(f"Cannot read currency conversion policy: {config_path}") from error
    except yaml.YAMLError as error:
        raise CurrencyConversionPolicyError(f"Invalid currency conversion policy: {config_path}") from error
    if not isinstance(raw, dict):
        raise CurrencyConversionPolicyError("currency conversion policy must be a mapping")

    version = raw.get("conversion_policy_version")
    if version != required_version:
        raise CurrencyConversionPolicyError(f"conversion_policy_version must be {required_version!r}")
    rate = raw.get("usd_to_vnd_rate")
    if isinstance(rate, bool) or not isinstance(rate, int) or rate <= 0:
        raise CurrencyConversionPolicyError("usd_to_vnd_rate must be a positive integer")
    return CurrencyConversionPolicy(
        version=version,
        usd_to_vnd_rate=rate,
        source=_required_text(raw, "source"),
        effective_date=_required_text(raw, "effective_date"),
    )
