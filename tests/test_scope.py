from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.scope import (
    REQUIRED_SCOPE_VERSION,
    ScopeConfigError,
    TitleScopeMatcher,
    load_scope_config,
)


class TitleScopeMatcherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.matcher = TitleScopeMatcher(load_scope_config())

    def test_default_configuration_has_the_required_version(self) -> None:
        config = load_scope_config()

        self.assertEqual(config.version, REQUIRED_SCOPE_VERSION)

    def test_configuration_rejects_an_unexpected_scope_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "scope.yaml"
            path.write_text("scope_version: old\n", encoding="utf-8")

            with self.assertRaisesRegex(ScopeConfigError, "scope_version"):
                load_scope_config(path)

    def test_hard_exclusions_take_precedence_over_accepted_terms(self) -> None:
        cases = {
            "QA Automation Engineer": "exclude_qa",
            "Data Engineer": "exclude_data",
            "Embedded Software Engineer": "exclude_embedded",
            "DevOps Engineer": "exclude_devops",
        }

        for title, rule_id in cases.items():
            with self.subTest(title=title):
                decision = self.matcher.match(title)

                self.assertEqual(decision.scope_status, "rejected")
                self.assertEqual(decision.rejection_reason, "hard_exclusion")
                self.assertIn(rule_id, decision.matched_patterns)

    def test_explicit_accepted_role_families_are_classified(self) -> None:
        cases = {
            "Senior Backend Engineer": "backend",
            "Frontend Developer": "frontend",
            "Full-Stack Software Engineer": "fullstack",
            "Mobile Application Developer": "mobile",
            "Web Developer": "web",
        }

        for title, family in cases.items():
            with self.subTest(title=title):
                decision = self.matcher.match(title)

                self.assertEqual(decision.scope_status, "accepted")
                self.assertEqual(decision.job_family, family)
                self.assertEqual(decision.rejection_reason, None)

    def test_framework_titles_require_an_explicit_role_marker(self) -> None:
        rejected = self.matcher.match("React")
        accepted = self.matcher.match("React Developer")

        self.assertEqual(rejected.scope_status, "rejected")
        self.assertEqual(rejected.rejection_reason, "missing_explicit_role")
        self.assertEqual(accepted.scope_status, "accepted")
        self.assertEqual(accepted.job_family, "frontend")

    def test_normalizes_vietnamese_and_framework_variants(self) -> None:
        cases = {
            "L\u1eadp tr\u00ecnh vi\u00ean Python": "backend",
            "Lap trinh vien Node.js": "backend",
            "L\u1eadp tr\u00ecnh vi\u00ean Android": "mobile",
            "L\u1eadp tr\u00ecnh vi\u00ean Frontend": "frontend",
            "K\u1ef9 s\u01b0 CNTT Ph\u1ea7n m\u1ec1m": "software",
            "C# Developer": "backend",
            "Senior C#/.NET Developer": "backend",
            "Full stack Engineer": "fullstack",
        }

        for title, family in cases.items():
            with self.subTest(title=title):
                decision = self.matcher.match(title)

                self.assertEqual(decision.scope_status, "accepted")
                self.assertEqual(decision.job_family, family)

    def test_missing_title_is_rejected_without_matching_rules(self) -> None:
        decision = self.matcher.match(None)

        self.assertEqual(decision.scope_status, "rejected")
        self.assertEqual(decision.rejection_reason, "missing_title")
        self.assertEqual(decision.matched_patterns, ())


if __name__ == "__main__":
    unittest.main()
