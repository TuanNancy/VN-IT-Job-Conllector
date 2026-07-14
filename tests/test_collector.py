from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.crawling.safety import BlockedPageError, ensure_not_blocked
from job_collector.crawling.engine import crawl_source
from job_collector.crawling.fetcher import FetchResponse
from job_collector.crawling.sources.base import ListingCandidate
from job_collector.crawling.sources.itviec import extract_listing_candidates as extract_itviec_candidates
from job_collector.crawling.sources.itviec import normalize_job_url as normalize_itviec_url
from job_collector.crawling.sources.itviec import ITviecSource
from job_collector.crawling.sources.topcv import extract_listing_candidates as extract_topcv_candidates
from job_collector.crawling.sources.topcv import normalize_job_url as normalize_topcv_url
from job_collector.crawling.sources.topcv import TopCVSource
from job_collector.crawling.sources.vietnamworks import extract_listing_candidates as extract_vietnamworks_candidates
from job_collector.crawling.sources.vietnamworks import normalize_job_url as normalize_vietnamworks_url
from job_collector.crawling.sources.vietnamworks import VietnamWorksSource
from job_collector.parsing.jobs import parse_raw_record, write_processed
from job_collector.quality.audit import build_quality_rows
from job_collector.storage.jsonl import append_jsonl, known_urls, read_jsonl


FIXTURES = Path(__file__).parent / "fixtures"


class FakeFetcher:
    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def fetch(self, url: str, timeout: int) -> FetchResponse:
        self.calls.append(url)
        if url not in self.pages:
            raise RuntimeError(f"Unexpected URL: {url}")
        return FetchResponse(url=url, html=self.pages[url], status=200)


class UrlValidationTests(unittest.TestCase):
    def test_itviec_default_keywords_use_valid_software_search_terms(self) -> None:
        source = ITviecSource()

        self.assertNotIn("software developer", source.default_keywords)
        self.assertFalse({"devops", "data", "tester"}.intersection(source.default_keywords))
        self.assertTrue(all("+" not in source.initial_listing_url(keyword).split("/it-jobs/")[1] for keyword in source.default_keywords))

    def test_itviec_accepts_only_canonical_job_detail_urls(self) -> None:
        self.assertEqual(
            normalize_itviec_url("/it-jobs/backend-engineer-example-company-1234?ref=search"),
            "https://itviec.com/it-jobs/backend-engineer-example-company-1234",
        )
        self.assertEqual(
            normalize_itviec_url("/it-jobs/backend-engineer-example-company-12345"),
            "https://itviec.com/it-jobs/backend-engineer-example-company-12345",
        )
        self.assertIsNone(normalize_itviec_url("/it-jobs/python?page=2"))
        self.assertIsNone(normalize_itviec_url("https://example.com/it-jobs/job-1234"))

    def test_topcv_accepts_only_canonical_job_detail_urls(self) -> None:
        self.assertEqual(
            normalize_topcv_url("/viec-lam/backend-developer/123456.html?source=search"),
            "https://www.topcv.vn/viec-lam/backend-developer/123456.html",
        )
        self.assertIsNone(normalize_topcv_url("/tim-viec-lam-it?page=2"))
        self.assertIsNone(normalize_topcv_url("https://example.com/viec-lam/job/123456.html"))

    def test_vietnamworks_accepts_only_canonical_public_job_detail_urls(self) -> None:
        self.assertEqual(
            normalize_vietnamworks_url("/backend-engineer-2072836-jv?utm_source=listing"),
            "https://www.vietnamworks.com/backend-engineer-2072836-jv",
        )
        self.assertIsNone(normalize_vietnamworks_url("/viec-lam?g=5"))
        self.assertIsNone(normalize_vietnamworks_url("/jobseekers/apply_online.php?id=2072836"))
        self.assertIsNone(normalize_vietnamworks_url("https://example.com/backend-engineer-2072836-jv"))

    def test_listing_fixtures_extract_title_aware_candidates(self) -> None:
        itviec_html = (FIXTURES / "itviec_listing.html").read_text(encoding="utf-8")
        topcv_html = (FIXTURES / "topcv_listing.html").read_text(encoding="utf-8")
        vietnamworks_html = (FIXTURES / "vietnamworks_listing.html").read_text(encoding="utf-8")

        self.assertEqual(
            extract_itviec_candidates(itviec_html),
            [
                ListingCandidate(
                    url="https://itviec.com/it-jobs/backend-engineer-example-company-1234",
                    title="Backend Engineer",
                )
            ],
        )
        self.assertEqual(
            extract_topcv_candidates(topcv_html),
            [
                ListingCandidate(
                    url="https://www.topcv.vn/viec-lam/backend-developer/123456.html",
                    title="Backend Developer",
                )
            ],
        )
        self.assertEqual(
            extract_vietnamworks_candidates(vietnamworks_html),
            [
                ListingCandidate(
                    url="https://www.vietnamworks.com/backend-engineer-2072836-jv",
                    title="Backend Engineer",
                )
            ],
        )

    def test_itviec_extracts_title_from_visible_data_url_listing_element(self) -> None:
        candidates = extract_itviec_candidates(
            '<h3 data-search--job-selection-target="jobTitle" data-url="/it-jobs/backend-engineer-example-company-1234">Backend Engineer</h3>'
        )

        self.assertEqual(
            candidates,
            [
                ListingCandidate(
                    url="https://itviec.com/it-jobs/backend-engineer-example-company-1234",
                    title="Backend Engineer",
                )
            ],
        )

    def test_sources_accept_only_the_immediate_canonical_next_listing_page(self) -> None:
        cases = [
            (
                ITviecSource(),
                "https://itviec.com/it-jobs/backend?page=1",
                '<a href="/it-jobs/backend?page=2" rel="next">Next</a>',
                "https://itviec.com/it-jobs/backend?page=2",
            ),
            (
                TopCVSource(),
                "https://www.topcv.vn/tim-viec-lam-it",
                '<a href="/tim-viec-lam-it?page=2" aria-label="Next page">Next</a>',
                "https://www.topcv.vn/tim-viec-lam-it?page=2",
            ),
            (
                VietnamWorksSource(),
                "https://www.vietnamworks.com/viec-lam?g=5",
                '<a href="/viec-lam?g=5&page=2" rel="next">Next</a>',
                "https://www.vietnamworks.com/viec-lam?g=5&page=2",
            ),
        ]

        for source, current_url, html, expected in cases:
            with self.subTest(source=source.name):
                self.assertEqual(source.next_listing_url(current_url, html), expected)
                self.assertIsNone(source.next_listing_url(current_url, html.replace("page=2", "page=3")))
                self.assertIsNone(source.next_listing_url(current_url, '<a href="https://example.com/?page=2" rel="next">Next</a>'))


class SafetyAndStorageTests(unittest.TestCase):
    def test_block_page_stops_the_crawl(self) -> None:
        with self.assertRaises(BlockedPageError):
            ensure_not_blocked("<title>Attention Required! | Cloudflare</title>", "https://example.com")

    def test_generic_block_phrase_in_otherwise_valid_page_body_is_not_a_challenge(self) -> None:
        ensure_not_blocked(
            "<title>Python Jobs in Viet Nam | ITviec</title><main>Access denied is documented in this help article.</main>",
            "https://example.com",
        )

    def test_generic_block_title_stops_the_crawl(self) -> None:
        with self.assertRaises(BlockedPageError):
            ensure_not_blocked("<title>Access Denied</title><main>Request rejected</main>", "https://example.com")

    def test_technical_cloudflare_tokens_alone_do_not_block_a_valid_job_page(self) -> None:
        ensure_not_blocked(
            "<title>Python Jobs in Viet Nam | ITviec</title><script>window.turnstile = {}; const marker = 'cf-chl';</script>",
            "https://example.com",
        )

    def test_cloudflare_challenge_title_stops_the_crawl_even_with_technical_tokens(self) -> None:
        with self.assertRaises(BlockedPageError):
            ensure_not_blocked("<title>Just a moment...</title><script>cf-chl turnstile</script>", "https://example.com")

    def test_known_urls_scans_all_prior_source_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir) / "itviec"
            append_jsonl(source_dir / "first.jsonl", {"url": "https://itviec.com/it-jobs/one-1234"})
            append_jsonl(source_dir / "second.jsonl", {"url": "https://itviec.com/it-jobs/two-1234"})

            self.assertEqual(
                known_urls(source_dir),
                {
                    "https://itviec.com/it-jobs/one-1234",
                    "https://itviec.com/it-jobs/two-1234",
                },
            )

    def test_known_urls_normalizes_persisted_tracking_urls(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir) / "itviec"
            append_jsonl(
                source_dir / "prior.jsonl",
                {"url": "https://itviec.com/it-jobs/backend-engineer-example-1234?utm_source=old"},
            )

            self.assertEqual(
                known_urls(source_dir, normalize_itviec_url),
                {"https://itviec.com/it-jobs/backend-engineer-example-1234"},
            )


class CrawlEngineTests(unittest.TestCase):
    def test_crawl_rejects_run_ids_that_could_escape_the_raw_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaisesRegex(ValueError, "run_id"):
                crawl_source(
                    source=ITviecSource(),
                    fetcher=FakeFetcher({}),
                    data_dir=Path(tmpdir) / "data",
                    run_id="../outside",
                    limit=1,
                    keywords=["python"],
                    pages_per_keyword=1,
                    delay_min=0,
                    delay_max=0,
                    timeout=10,
                    retries=0,
                )

    def test_crawl_writes_raw_record_and_deduplicates_later_runs(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("python")
        detail_url = "https://itviec.com/it-jobs/backend-engineer-example-company-1234"
        fetcher = FakeFetcher(
            {
                "https://itviec.com/robots.txt": "User-agent: *\nAllow: /",
                listing_url: '<a href="/it-jobs/backend-engineer-example-company-1234">Backend Engineer</a>',
                detail_url: '<script type="application/ld+json">{"@type":"JobPosting","title":"Backend Engineer"}</script>',
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            first = crawl_source(
                source=source,
                fetcher=fetcher,
                data_dir=data_dir,
                run_id="first",
                limit=1,
                keywords=["python"],
                pages_per_keyword=1,
                delay_min=0,
                delay_max=0,
                timeout=10,
                retries=0,
            )
            second = crawl_source(
                source=source,
                fetcher=fetcher,
                data_dir=data_dir,
                run_id="second",
                limit=1,
                keywords=["python"],
                pages_per_keyword=1,
                delay_min=0,
                delay_max=0,
                timeout=10,
                retries=0,
            )

            records = list(read_jsonl(data_dir / "raw" / "itviec" / "first.jsonl"))
            self.assertEqual(first.saved_records, 1)
            self.assertEqual(records[0]["url"], detail_url)
            self.assertEqual(second.saved_records, 0)
            self.assertEqual(second.skipped_existing, 1)

    def test_crawl_skips_legacy_processed_url_before_detail_fetch(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("python")
        detail_url = "https://itviec.com/it-jobs/backend-engineer-example-company-1234"
        fetcher = FakeFetcher(
            {
                "https://itviec.com/robots.txt": "User-agent: *\nAllow: /",
                listing_url: '<a href="/it-jobs/backend-engineer-example-company-1234">Backend Engineer</a>',
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            append_jsonl(data_dir / "processed" / "legacy.jsonl", {"url": f"{detail_url}?ref=legacy"})

            summary = crawl_source(
                source=source,
                fetcher=fetcher,
                data_dir=data_dir,
                run_id="processed-dedup",
                limit=1,
                keywords=["python"],
                pages_per_keyword=1,
                delay_min=0,
                delay_max=0,
                timeout=10,
                retries=0,
            )

            self.assertEqual(summary.skipped_existing, 1)
            self.assertEqual(summary.detail_requests, 0)
            self.assertNotIn(detail_url, fetcher.calls)

    def test_crawl_stops_source_when_a_listing_is_a_block_page(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("python")
        fetcher = FakeFetcher(
            {
                "https://itviec.com/robots.txt": "User-agent: *\nAllow: /",
                listing_url: "<title>Attention Required! | Cloudflare</title>",
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            summary = crawl_source(
                source=source,
                fetcher=fetcher,
                data_dir=Path(tmpdir) / "data",
                run_id="blocked",
                limit=1,
                keywords=["python"],
                pages_per_keyword=1,
                delay_min=0,
                delay_max=0,
                timeout=10,
                retries=0,
            )

            self.assertEqual(summary.status, "blocked")
            self.assertEqual(summary.saved_records, 0)


class ParsingTests(unittest.TestCase):
    def test_parses_jobposting_jsonld_without_requiring_live_html(self) -> None:
        record = {
            "source": "itviec",
            "url": "https://itviec.com/it-jobs/backend-engineer-example-company-1234",
            "job_id": "itviec_backend-engineer-example-company-1234",
            "scraped_at": "2026-07-13T00:00:00+00:00",
            "json_ld": [
                {
                    "@type": "JobPosting",
                    "title": "Backend Engineer",
                    "hiringOrganization": {"name": "Example Company"},
                    "jobLocation": {"address": {"addressLocality": "Ho Chi Minh City"}},
                    "description": "Build reliable services.",
                    "datePosted": "2026-07-12",
                    "validThrough": "2026-08-12",
                    "employmentType": "FULL_TIME",
                }
            ],
            "visible_text": "Backend Engineer\nPython\n3 years experience",
        }

        parsed = parse_raw_record(record)

        self.assertEqual(parsed["parse_status"], "ok")
        self.assertEqual(parsed["title"], "Backend Engineer")
        self.assertEqual(parsed["company"], "Example Company")
        self.assertEqual(parsed["location"], "Ho Chi Minh City")
        self.assertEqual(parsed["posted_at"], "2026-07-12")
        self.assertEqual(parsed["employment_type"], "FULL_TIME")

    def test_processed_output_and_quality_audit_use_the_clean_schema(self) -> None:
        record = parse_raw_record(
            {
                "source": "topcv",
                "url": "https://www.topcv.vn/viec-lam/backend-developer/123456.html",
                "job_id": "topcv_123456",
                "scraped_at": "2026-07-13T00:00:00+00:00",
                "json_ld": [{"@type": "JobPosting", "title": "Backend Developer"}],
            }
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            jsonl_path, csv_path = write_processed([record], Path(tmpdir) / "processed" / "sample_clean")

            quality = {row["metric"]: row["value"] for row in build_quality_rows(read_jsonl(jsonl_path))}

            self.assertTrue(csv_path.exists())
            self.assertEqual(quality["records"], 1)
            self.assertEqual(quality["parse_ok"], 1)


if __name__ == "__main__":
    unittest.main()
