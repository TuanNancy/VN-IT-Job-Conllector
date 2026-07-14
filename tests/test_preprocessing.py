from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.parsing.experience import normalize_experience
from job_collector.parsing.jobs import CLEAN_FIELDNAMES, parse_raw_record
from job_collector.parsing.skills import SkillTaxonomyError, load_skill_taxonomy
from job_collector.quality.audit import build_quality_rows


class SkillAndExperienceTests(unittest.TestCase):
    def test_skill_taxonomy_normalizes_framework_variants_without_description_inference(self) -> None:
        taxonomy = load_skill_taxonomy()

        matched = taxonomy.match(["Python", "C#/.NET", "Node.js", "Python"])
        missing = taxonomy.match([])
        unmatched = taxonomy.match(["Unlisted Proprietary Tool"])

        self.assertEqual(matched.skill_ids, ("python", "dotnet", "nodejs"))
        self.assertEqual(matched.parse_status, "matched")
        self.assertEqual(missing.parse_status, "missing")
        self.assertEqual(unmatched.parse_status, "unmatched")

    def test_skill_taxonomy_requires_the_expected_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "skills.yaml"
            path.write_text("skill_taxonomy_version: old\nskills: []\n", encoding="utf-8")

            with self.assertRaisesRegex(SkillTaxonomyError, "skill_taxonomy_version"):
                load_skill_taxonomy(path)

    def test_experience_parser_handles_explicit_ranges_and_open_requirements(self) -> None:
        cases = {
            "2-4 years experience": (2, 4, "numeric_range"),
            "T\u1eeb 3 n\u0103m kinh nghi\u1ec7m": (3, None, "numeric_minimum"),
            "18 months of experience": (1.5, 1.5, "numeric_single"),
            "3+ years": (3, None, "numeric_minimum"),
            "No experience required": (0, 0, "numeric_single"),
        }

        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                result = normalize_experience(raw)

                self.assertEqual((result.minimum, result.maximum, result.parse_status), expected)

    def test_experience_parser_rejects_ambiguous_or_title_only_values(self) -> None:
        self.assertEqual(normalize_experience("Senior Engineer").parse_status, "unknown")
        self.assertEqual(normalize_experience("More than 3 years").parse_status, "ambiguous")
        self.assertEqual(normalize_experience("5").parse_status, "unknown")

    def test_parser_emits_model_preprocessing_fields(self) -> None:
        parsed = parse_raw_record(
            {
                "source": "itviec",
                "url": "https://itviec.com/it-jobs/backend-engineer-example-1234",
                "job_id": "itviec_backend-engineer-example-1234",
                "scraped_at": "2026-07-14T00:00:00+00:00",
                "detail_title": "Backend Engineer",
                "scope_status": "accepted",
                "job_family": "backend",
                "json_ld": [
                    {
                        "@type": "JobPosting",
                        "title": "Backend Engineer",
                        "skills": ["Python", "Django"],
                        "experienceRequirements": "2-4 years",
                    }
                ],
            }
        )

        self.assertEqual(parsed["skill_ids"], ["python", "django"])
        self.assertEqual(parsed["skill_parse_status"], "matched")
        self.assertEqual(parsed["experience_min_years"], 2)
        self.assertEqual(parsed["experience_max_years"], 4)
        self.assertEqual(parsed["experience_parse_status"], "numeric_range")
        self.assertTrue(all(field in CLEAN_FIELDNAMES for field in parsed))

    def test_quality_report_counts_skill_and_experience_coverage(self) -> None:
        rows = build_quality_rows(
            [
                {
                    "url": "https://example.com/one",
                    "skills": ["Python"],
                    "skill_parse_status": "matched",
                    "experience_raw": "2 years",
                    "experience_parse_status": "numeric_single",
                },
                {
                    "url": "https://example.com/two",
                    "skills": [],
                    "skill_parse_status": "missing",
                    "experience_raw": None,
                    "experience_parse_status": "missing",
                },
            ]
        )
        metrics = {(row["metric"], row["dimension"], row["dimension_value"]): row["value"] for row in rows}

        self.assertEqual(metrics[("skills_matched", "", "")], 1)
        self.assertEqual(metrics[("skills_missing", "", "")], 1)
        self.assertEqual(metrics[("experience_numeric", "", "")], 1)
        self.assertEqual(metrics[("experience_missing", "", "")], 1)


if __name__ == "__main__":
    unittest.main()
