from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.parsing.jobs import CLEAN_FIELDNAMES, parse_raw_record
from job_collector.quality.audit import build_quality_rows


def raw_record() -> dict[str, object]:
    return {
        "source": "itviec",
        "url": "https://itviec.com/it-jobs/backend-engineer-example-1234",
        "job_id": "itviec_backend-engineer-example-1234",
        "scraped_at": "2026-07-14T00:00:00+00:00",
        "discovered_from_url": "https://itviec.com/it-jobs/backend?page=1",
        "listing_title": "Backend Engineer",
        "detail_title": "Senior Backend Engineer",
        "scope_status": "accepted",
        "job_family": "backend",
        "matched_patterns": ["family_backend"],
        "rejection_reason": None,
        "title_scope_version": "v1",
        "json_ld": [
            {
                "@type": "JobPosting",
                "title": "Backend Engineer",
                "baseSalary": {
                    "currency": "VND",
                    "value": {"minValue": 20000000, "maxValue": 30000000, "unitText": "MONTH"},
                },
            }
        ],
    }


class ParsingScopeAndSalaryTests(unittest.TestCase):
    def test_processed_record_uses_authoritative_title_and_propagates_scope_metadata(self) -> None:
        parsed = parse_raw_record(raw_record())

        self.assertEqual(parsed["title"], "Senior Backend Engineer")
        self.assertEqual(parsed["listing_url"], "https://itviec.com/it-jobs/backend?page=1")
        self.assertEqual(parsed["listing_title"], "Backend Engineer")
        self.assertEqual(parsed["detail_title"], "Senior Backend Engineer")
        self.assertEqual(parsed["job_family"], "backend")
        self.assertEqual(parsed["title_scope_version"], "v1")
        self.assertEqual(parsed["seniority"], "senior")
        self.assertEqual(parsed["salary_min"], 20000000)
        self.assertEqual(parsed["salary_max"], 30000000)
        self.assertEqual(parsed["salary_currency"], "VND")
        self.assertEqual(parsed["salary_period"], "monthly")
        self.assertEqual(parsed["salary_parse_status"], "numeric_range")
        self.assertEqual(parsed["salary_representation"], "range")
        self.assertTrue(all(field in CLEAN_FIELDNAMES for field in parsed))

    def test_missing_jsonld_keeps_scope_metadata(self) -> None:
        record = raw_record()
        record["json_ld"] = []

        parsed = parse_raw_record(record)

        self.assertEqual(parsed["parse_status"], "missing_jobposting_jsonld")
        self.assertEqual(parsed["listing_title"], "Backend Engineer")
        self.assertEqual(parsed["detail_title"], "Senior Backend Engineer")
        self.assertEqual(parsed["scope_status"], "accepted")
        self.assertEqual(parsed["job_family"], "backend")

    def test_negotiable_source_salary_is_retained_without_inventing_numbers(self) -> None:
        record = raw_record()
        record["json_ld"] = [{"@type": "JobPosting", "title": "Backend Engineer"}]
        record["source_salary_raw"] = "Negotiable"

        parsed = parse_raw_record(record)

        self.assertEqual(parsed["salary_raw"], "Negotiable")
        self.assertEqual(parsed["salary_parse_status"], "negotiable")
        self.assertEqual(parsed["salary_representation"], "negotiable")
        self.assertIsNone(parsed["salary_min"])
        self.assertIsNone(parsed["salary_max"])

    def test_verified_source_salary_requires_explicit_currency_and_period(self) -> None:
        record = raw_record()
        record["json_ld"] = [{"@type": "JobPosting", "title": "Backend Engineer"}]
        record["source_salary_raw"] = "20,000,000 - 30,000,000 VND/month"

        parsed = parse_raw_record(record)

        self.assertEqual(parsed["salary_min"], 20000000)
        self.assertEqual(parsed["salary_max"], 30000000)
        self.assertEqual(parsed["salary_currency"], "VND")
        self.assertEqual(parsed["salary_period"], "monthly")
        self.assertEqual(parsed["salary_parse_status"], "numeric_range")

    def test_topcv_visible_salary_recovers_a_range_when_jsonld_has_only_one_bound(self) -> None:
        record = raw_record()
        record["source"] = "topcv"
        record["json_ld"] = [
            {
                "@type": "JobPosting",
                "title": "Backend Engineer",
                "baseSalary": {
                    "currency": "VND",
                    "value": {"maxValue": 30000000, "unitText": "MONTH"},
                },
            }
        ]
        record["html"] = """
            <div class="job-detail__info--section section-salary">
              <div class="job-detail__info--section-content-value">20 - 30 triệu</div>
            </div>
        """

        parsed = parse_raw_record(record)

        self.assertEqual(parsed["salary_raw"], "20 - 30 triệu")
        self.assertEqual(parsed["salary_min"], 20000000)
        self.assertEqual(parsed["salary_max"], 30000000)
        self.assertEqual(parsed["salary_currency"], "VND")
        self.assertEqual(parsed["salary_period"], "monthly")
        self.assertEqual(parsed["salary_parse_status"], "numeric_range")

    def test_topcv_visible_salary_rejects_ambiguous_starting_salary(self) -> None:
        record = raw_record()
        record["source"] = "topcv"
        record["json_ld"] = [
            {
                "@type": "JobPosting",
                "title": "Backend Engineer",
                "baseSalary": {
                    "currency": "VND",
                    "value": {"maxValue": 30000000, "unitText": "MONTH"},
                },
            }
        ]
        record["html"] = """
            <div class="job-detail__info--section section-salary">
              <div class="job-detail__info--section-content-value">Từ 20 triệu</div>
            </div>
        """

        parsed = parse_raw_record(record)

        self.assertEqual(parsed["salary_parse_status"], "numeric_partial")
        self.assertIsNone(parsed["salary_min"])
        self.assertEqual(parsed["salary_max"], 30000000)

    def test_negotiable_salary_retains_explicit_currency_and_period(self) -> None:
        record = raw_record()
        record["json_ld"] = [{"@type": "JobPosting", "title": "Backend Engineer"}]
        record["source_salary_raw"] = "Negotiable USD/month"

        parsed = parse_raw_record(record)

        self.assertEqual(parsed["salary_parse_status"], "negotiable")
        self.assertEqual(parsed["salary_currency"], "USD")
        self.assertEqual(parsed["salary_period"], "monthly")

    def test_quality_report_distinguishes_salary_states_and_dimension_coverage(self) -> None:
        comparable = parse_raw_record(raw_record())
        negotiable = parse_raw_record(
            {
                **raw_record(),
                "detail_title": "Frontend Developer",
                "job_family": "frontend",
                "source_salary_raw": "Negotiable",
                "json_ld": [{"@type": "JobPosting", "title": "Frontend Developer"}],
            }
        )
        rows = build_quality_rows([comparable, negotiable])
        metrics = {
            (row["metric"], row["dimension"], row["dimension_value"]): row["value"]
            for row in rows
        }

        self.assertEqual(metrics[("salary_numeric", "", "")], 1)
        self.assertEqual(metrics[("salary_negotiable", "", "")], 1)
        self.assertEqual(metrics[("salary_comparable", "", "")], 1)
        self.assertEqual(metrics[("salary_min", "salary_comparable_group", "VND:monthly")], 20000000)
        self.assertEqual(metrics[("salary_numeric_missing", "job_family", "frontend")], 1)


if __name__ == "__main__":
    unittest.main()
