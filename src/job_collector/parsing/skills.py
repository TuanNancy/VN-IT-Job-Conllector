from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from job_collector.scope import normalize_title


REQUIRED_SKILL_TAXONOMY_VERSION = "v1"


class SkillTaxonomyError(ValueError):
    """Raised when the editable skill taxonomy is invalid."""


@dataclass(frozen=True)
class SkillRule:
    id: str
    label: str
    patterns: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class SkillMatch:
    skill_ids: tuple[str, ...]
    parse_status: str


@dataclass(frozen=True)
class SkillTaxonomy:
    version: str
    rules: tuple[SkillRule, ...]

    def match(self, raw_skills: list[str]) -> SkillMatch:
        normalized = [normalize_title(value) for value in raw_skills if normalize_title(value)]
        if not normalized:
            return SkillMatch(skill_ids=(), parse_status="missing")
        matched = tuple(
            rule.id
            for rule in self.rules
            if any(pattern.search(value) for pattern in rule.patterns for value in normalized)
        )
        return SkillMatch(skill_ids=matched, parse_status="matched" if matched else "unmatched")


def _default_config_path() -> Path:
    return Path(__file__).resolve().parents[3] / "config" / "skill_taxonomy.yaml"


def load_skill_taxonomy(
    path: Path | None = None,
    *,
    required_version: str = REQUIRED_SKILL_TAXONOMY_VERSION,
) -> SkillTaxonomy:
    config_path = path or _default_config_path()
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SkillTaxonomyError(f"Cannot read skill taxonomy: {config_path}") from error
    except yaml.YAMLError as error:
        raise SkillTaxonomyError(f"Invalid YAML in skill taxonomy: {config_path}") from error
    if not isinstance(raw, dict):
        raise SkillTaxonomyError("skill taxonomy must be a mapping")
    if raw.get("skill_taxonomy_version") != required_version:
        raise SkillTaxonomyError(f"skill_taxonomy_version must be {required_version!r}")

    entries = raw.get("skills")
    if not isinstance(entries, list) or not entries:
        raise SkillTaxonomyError("skills must be a non-empty list")
    rules: list[SkillRule] = []
    seen_ids: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise SkillTaxonomyError("skills entries must be mappings")
        rule_id = entry.get("id")
        label = entry.get("label")
        patterns = entry.get("patterns")
        if not isinstance(rule_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", rule_id):
            raise SkillTaxonomyError("skills has an invalid rule id")
        if rule_id in seen_ids:
            raise SkillTaxonomyError(f"duplicate skill id: {rule_id}")
        if not isinstance(label, str) or not label.strip():
            raise SkillTaxonomyError(f"skills.{rule_id}.label is required")
        if not isinstance(patterns, list) or not patterns or not all(isinstance(pattern, str) and pattern for pattern in patterns):
            raise SkillTaxonomyError(f"skills.{rule_id}.patterns must be a non-empty string list")
        try:
            compiled = tuple(re.compile(pattern) for pattern in patterns)
        except re.error as error:
            raise SkillTaxonomyError(f"invalid pattern in skills.{rule_id}: {error}") from error
        seen_ids.add(rule_id)
        rules.append(SkillRule(id=rule_id, label=label.strip(), patterns=compiled))
    return SkillTaxonomy(version=required_version, rules=tuple(rules))
