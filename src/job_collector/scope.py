from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


REQUIRED_SCOPE_VERSION = "v1"


class ScopeConfigError(ValueError):
    """Raised when the editable software-development scope config is invalid."""


@dataclass(frozen=True)
class ScopeRule:
    id: str
    patterns: tuple[re.Pattern[str], ...]
    family: str | None = None


@dataclass(frozen=True)
class ScopeConfig:
    version: str
    hard_exclusions: tuple[ScopeRule, ...]
    accepted_families: tuple[ScopeRule, ...]
    frameworks: tuple[ScopeRule, ...]
    role_markers: tuple[ScopeRule, ...]


@dataclass(frozen=True)
class ScopeDecision:
    scope_status: str
    job_family: str | None
    matched_patterns: tuple[str, ...]
    rejection_reason: str | None
    title_scope_version: str


def normalize_title(title: str | None) -> str:
    if not isinstance(title, str):
        return ""
    text = unicodedata.normalize("NFD", title.casefold())
    text = "".join(character for character in text if unicodedata.category(character) != "Mn")
    text = text.replace("đ", "d")
    text = re.sub(r"\bc\s*#", "csharp", text)
    text = re.sub(r"\basp\s*\.\s*net\b", "aspnet", text)
    text = re.sub(r"(?<!\w)\.\s*net\b", "dotnet", text)
    text = re.sub(r"\bnode\s*\.\s*js\b", "nodejs", text)
    text = re.sub(r"\bnest\s*\.\s*js\b", "nestjs", text)
    text = re.sub(r"\bnext\s*\.\s*js\b", "nextjs", text)
    text = re.sub(r"\breact\s+native\b", "reactnative", text)
    text = re.sub(r"\bfull\s*[-/]?\s*stack\b", "fullstack", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _default_config_path() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "software_dev_scope.yaml"


def _rules_from_config(
    value: Any,
    section: str,
    seen_ids: set[str],
    *,
    requires_family: bool,
) -> tuple[ScopeRule, ...]:
    if not isinstance(value, list) or not value:
        raise ScopeConfigError(f"{section} must be a non-empty list")

    rules: list[ScopeRule] = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ScopeConfigError(f"{section} entries must be mappings")
        rule_id = entry.get("id")
        patterns = entry.get("patterns")
        family = entry.get("family")
        if not isinstance(rule_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", rule_id):
            raise ScopeConfigError(f"{section} has an invalid rule id")
        if rule_id in seen_ids:
            raise ScopeConfigError(f"duplicate scope rule id: {rule_id}")
        if not isinstance(patterns, list) or not patterns or not all(isinstance(item, str) and item for item in patterns):
            raise ScopeConfigError(f"{section}.{rule_id}.patterns must be a non-empty string list")
        if requires_family and (not isinstance(family, str) or not family):
            raise ScopeConfigError(f"{section}.{rule_id}.family is required")
        if not requires_family:
            family = None
        try:
            compiled = tuple(re.compile(pattern) for pattern in patterns)
        except re.error as error:
            raise ScopeConfigError(f"invalid pattern in {section}.{rule_id}: {error}") from error
        seen_ids.add(rule_id)
        rules.append(ScopeRule(id=rule_id, patterns=compiled, family=family))
    return tuple(rules)


def load_scope_config(path: Path | None = None, *, required_version: str = REQUIRED_SCOPE_VERSION) -> ScopeConfig:
    config_path = path or _default_config_path()
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ScopeConfigError(f"Cannot read scope config: {config_path}") from error
    except yaml.YAMLError as error:
        raise ScopeConfigError(f"Invalid YAML in scope config: {config_path}") from error
    if not isinstance(raw, dict):
        raise ScopeConfigError("scope config must be a mapping")

    version = raw.get("scope_version")
    if version != required_version:
        raise ScopeConfigError(f"scope_version must be {required_version!r}")

    seen_ids: set[str] = set()
    return ScopeConfig(
        version=version,
        hard_exclusions=_rules_from_config(raw.get("hard_exclusions"), "hard_exclusions", seen_ids, requires_family=False),
        accepted_families=_rules_from_config(raw.get("accepted_families"), "accepted_families", seen_ids, requires_family=True),
        frameworks=_rules_from_config(raw.get("frameworks"), "frameworks", seen_ids, requires_family=True),
        role_markers=_rules_from_config(raw.get("role_markers"), "role_markers", seen_ids, requires_family=False),
    )


def _matched_rule_ids(rules: tuple[ScopeRule, ...], normalized_title: str) -> tuple[str, ...]:
    return tuple(rule.id for rule in rules if any(pattern.search(normalized_title) for pattern in rule.patterns))


class TitleScopeMatcher:
    def __init__(self, config: ScopeConfig) -> None:
        self._config = config

    def match(self, title: str | None) -> ScopeDecision:
        normalized = normalize_title(title)
        if not normalized:
            return ScopeDecision(
                scope_status="rejected",
                job_family=None,
                matched_patterns=(),
                rejection_reason="missing_title",
                title_scope_version=self._config.version,
            )

        hard_exclusions = _matched_rule_ids(self._config.hard_exclusions, normalized)
        if hard_exclusions:
            return ScopeDecision(
                scope_status="rejected",
                job_family=None,
                matched_patterns=hard_exclusions,
                rejection_reason="hard_exclusion",
                title_scope_version=self._config.version,
            )

        for rule in self._config.accepted_families:
            if any(pattern.search(normalized) for pattern in rule.patterns):
                return ScopeDecision(
                    scope_status="accepted",
                    job_family=rule.family,
                    matched_patterns=(rule.id,),
                    rejection_reason=None,
                    title_scope_version=self._config.version,
                )

        role_markers = _matched_rule_ids(self._config.role_markers, normalized)
        for rule in self._config.frameworks:
            if any(pattern.search(normalized) for pattern in rule.patterns):
                if role_markers:
                    return ScopeDecision(
                        scope_status="accepted",
                        job_family=rule.family,
                        matched_patterns=(rule.id, *role_markers),
                        rejection_reason=None,
                        title_scope_version=self._config.version,
                    )
                return ScopeDecision(
                    scope_status="rejected",
                    job_family=None,
                    matched_patterns=(rule.id,),
                    rejection_reason="missing_explicit_role",
                    title_scope_version=self._config.version,
                )

        return ScopeDecision(
            scope_status="rejected",
            job_family=None,
            matched_patterns=(),
            rejection_reason="missing_explicit_role",
            title_scope_version=self._config.version,
        )
