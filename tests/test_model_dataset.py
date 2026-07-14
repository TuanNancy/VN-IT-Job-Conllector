from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.dataset.model import ModelDatasetError, build_model_dataset, write_model_dataset
from job_collector.parsing.skills import load_skill_taxonomy


def processed_record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "source": "itviec",
        "url": "https://itviec.com/it-jobs/backend-engineer-1234",
        "scope_status": "accepted",
        "parse_status": "ok",
        "salary_parse_status": "numeric_range",
        "salary_currency": "VND",
        "salary_period": "monthly",
        "salary_min": 20000000,
        "salary_max": 30000000,
        "job_family": "backend",
        "seniority": "senior",
        "location": "Ho Chi Minh City",
        "experience_min_years": 3,
        "experience_max_years": 5,
        "experience_parse_status": "numeric_range",
        "skill_taxonomy_version": "v1",
        "skill_parse_status": "matched",
        "skill_ids": ["python", "django"],
        "company": "Example Company",
        "title": "Senior Backend Engineer",
        "posted_at": "2026-07-14",
        "scraped_at": "2026-07-14T00:00:00+00:00",
    }
    record.update(overrides)
    return record


class ModelDatasetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.taxonomy = load_skill_taxonomy()

    def test_model_dataset_filters_records_and_creates_scalar_skill_features(self) -> None:
        eligible = processed_record()
        excluded = processed_record(url="https://itviec.com/it-jobs/no-salary-1234", salary_parse_status="negotiable")

        result = build_model_dataset([eligible, excluded], self.taxonomy)

        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.records[0]["salary_midpoint_vnd_monthly"], 25000000)
        self.assertEqual(result.records[0]["skill_python"], 1)
        self.assertEqual(result.records[0]["skill_java"], 0)
        self.assertEqual(result.quality["model_excluded"], 1)

    def test_model_dataset_audits_exclusion_reasons_and_rejects_unsupported_sources(self) -> None:
        excluded_scope = processed_record(
            url="https://itviec.com/it-jobs/out-of-scope-1234",
            scope_status="rejected",
        )
        unsupported_source = processed_record(
            source="topdev",
            url="https://topdev.vn/viec-lam/backend-engineer-1234",
        )

        result = build_model_dataset([processed_record(), excluded_scope, unsupported_source], self.taxonomy)

        excluded_reasons = {
            row["reason"]
            for row in result.dedup_audit
            if row["action"] == "excluded"
        }
        self.assertEqual(excluded_reasons, {"scope_not_accepted", "unsupported_source"})
        self.assertEqual(result.quality["excluded_scope_not_accepted"], 1)
        self.assertEqual(result.quality["excluded_unsupported_source"], 1)

    def test_model_dataset_converts_usd_monthly_salary_using_the_versioned_fixed_rate(self) -> None:
        usd_salary = processed_record(
            url="https://itviec.com/it-jobs/usd-backend-engineer-1234",
            salary_currency="USD",
            salary_min=1000,
            salary_max=1500,
        )

        result = build_model_dataset([usd_salary], self.taxonomy)

        self.assertEqual(len(result.records), 1)
        record = result.records[0]
        self.assertEqual(record["salary_min_vnd_monthly"], 26000000)
        self.assertEqual(record["salary_max_vnd_monthly"], 39000000)
        self.assertEqual(record["salary_source_currency"], "USD")
        self.assertEqual(record["salary_conversion_status"], "fixed_usd_to_vnd")
        self.assertEqual(record["salary_conversion_rate_vnd_per_usd"], 26000)
        self.assertEqual(record["salary_conversion_policy_version"], "v1")
        self.assertEqual(result.quality["model_converted_usd"], 1)

    def test_model_dataset_deduplicates_exact_urls_and_strict_cross_source_identity(self) -> None:
        duplicate_url = processed_record(company=None, scraped_at="2026-07-13T00:00:00+00:00")
        cross_source = processed_record(
            source="topcv",
            url="https://www.topcv.vn/viec-lam/backend/123456.html",
            scraped_at="2026-07-15T00:00:00+00:00",
        )

        result = build_model_dataset([duplicate_url, processed_record(), cross_source], self.taxonomy)

        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.records[0]["source_count"], 2)
        self.assertEqual(result.quality["exact_url_duplicates"], 1)
        self.assertEqual(result.quality["cross_source_duplicates"], 1)

    def test_model_dataset_keeps_rows_without_a_strict_cross_source_identity(self) -> None:
        missing_posted_date = processed_record(
            source="topcv",
            url="https://www.topcv.vn/viec-lam/backend/123456.html",
            posted_at=None,
        )

        result = build_model_dataset([processed_record(), missing_posted_date], self.taxonomy)

        self.assertEqual(len(result.records), 2)
        self.assertEqual(result.quality["cross_source_duplicates"], 0)

    def test_model_dataset_rejects_mixed_skill_taxonomy_versions(self) -> None:
        incompatible = processed_record(skill_taxonomy_version="v2")

        with self.assertRaises(ModelDatasetError):
            build_model_dataset([incompatible], self.taxonomy)

    def test_empty_eligible_dataset_keeps_the_full_colab_schema(self) -> None:
        result = build_model_dataset([processed_record(salary_parse_status="negotiable")], self.taxonomy)

        with tempfile.TemporaryDirectory() as tmpdir:
            model_path, _, _ = write_model_dataset(result, Path(tmpdir), "empty")
            header = model_path.read_text(encoding="utf-8-sig").splitlines()[0]

        self.assertIn("skill_python", header)
        self.assertIn("salary_midpoint_vnd_monthly", header)


if __name__ == "__main__":
    unittest.main()
