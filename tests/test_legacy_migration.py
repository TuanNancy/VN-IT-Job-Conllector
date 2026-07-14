from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.dataset.legacy import migrate_legacy_record
from job_collector.parsing.skills import load_skill_taxonomy
from job_collector.scope import TitleScopeMatcher, load_scope_config


class LegacyMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.matcher = TitleScopeMatcher(load_scope_config())
        self.taxonomy = load_skill_taxonomy()

    def test_migrates_comparable_web_developer_record_into_current_contract(self) -> None:
        migrated = migrate_legacy_record(
            {
                "source": "topcv",
                "url": "https://www.topcv.vn/viec-lam/backend-developer/123456.html",
                "job_id": "topcv_123456",
                "title": "Backend Developer (Python)",
                "company": "Example Company",
                "location": "Ha Noi",
                "salary_raw": "20,000,000 - 40,000,000 VND",
                "salary_min": 20000000,
                "salary_max": 40000000,
                "salary_currency": "VND",
                "salary_period": "month",
                "skills": ["Python", "Django", "Docker"],
                "experience_raw": "2-4 years",
                "experience_min": 2,
                "experience_max": 4,
                "parse_status": "ok",
                "posted_at": "2026-07-01",
                "scraped_at": "2026-07-02T00:00:00+00:00",
            },
            self.matcher,
            self.taxonomy,
        )

        self.assertEqual(migrated["scope_status"], "accepted")
        self.assertEqual(migrated["job_family"], "backend")
        self.assertEqual(migrated["salary_period"], "monthly")
        self.assertEqual(migrated["salary_parse_status"], "numeric_range")
        self.assertEqual(migrated["skill_ids"], ["python", "django", "docker"])
        self.assertEqual(migrated["experience_min_years"], 2)
        self.assertEqual(migrated["experience_max_years"], 4)

    def test_reclassifies_out_of_scope_legacy_records_without_deleting_them(self) -> None:
        migrated = migrate_legacy_record(
            {
                "source": "itviec",
                "url": "https://itviec.com/it-jobs/devops-engineer-example-1234",
                "job_id": "itviec_devops-engineer-example-1234",
                "title": "DevOps Engineer",
                "salary_raw": "30,000,000 - 40,000,000 VND",
                "salary_min": 30000000,
                "salary_max": 40000000,
                "salary_currency": "VND",
                "salary_period": "month",
                "parse_status": "ok",
            },
            self.matcher,
            self.taxonomy,
        )

        self.assertEqual(migrated["scope_status"], "rejected")
        self.assertEqual(migrated["rejection_reason"], "hard_exclusion")
        self.assertEqual(migrated["job_family"], None)

    def test_preserves_negotiable_salary_without_creating_numeric_values(self) -> None:
        migrated = migrate_legacy_record(
            {
                "source": "topcv",
                "url": "https://www.topcv.vn/viec-lam/frontend-developer/123456.html",
                "job_id": "topcv_123456",
                "title": "Frontend Developer",
                "salary_raw": "Thoả thuận",
                "skills": [],
                "experience_raw": "3 years",
                "parse_status": "ok",
            },
            self.matcher,
            self.taxonomy,
        )

        self.assertEqual(migrated["salary_parse_status"], "negotiable")
        self.assertIsNone(migrated["salary_min"])
        self.assertIsNone(migrated["salary_max"])


if __name__ == "__main__":
    unittest.main()
