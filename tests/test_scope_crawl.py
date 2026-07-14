from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
FIXTURES = Path(__file__).parent / "fixtures"

from job_collector.crawling.engine import crawl_source
from job_collector.crawling.fetcher import FetchResponse
from job_collector.crawling.sources.itviec import ITviecSource
from job_collector.crawling.sources.vietnamworks import VietnamWorksSource
from job_collector.parsing.jobs import parse_raw_record, write_processed
from job_collector.storage.jsonl import read_jsonl


class RecordingFetcher:
    def __init__(self, pages: dict[str, list[FetchResponse | Exception]]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def fetch(self, url: str, timeout: int) -> FetchResponse:
        self.calls.append(url)
        responses = self.pages.get(url)
        if not responses:
            raise RuntimeError(f"Unexpected URL: {url}")
        response = responses.pop(0) if len(responses) > 1 else responses[0]
        if isinstance(response, Exception):
            raise response
        return response


def response(url: str, html: str, status: int | None = 200) -> FetchResponse:
    return FetchResponse(url=url, html=html, status=status)


class ScopeCrawlTests(unittest.TestCase):
    def _crawl(
        self,
        fetcher: RecordingFetcher,
        data_dir: Path,
        *,
        run_id: str = "scope",
        pages_per_keyword: int = 1,
    ):
        return crawl_source(
            source=ITviecSource(),
            fetcher=fetcher,
            data_dir=data_dir,
            run_id=run_id,
            limit=2,
            keywords=["backend"],
            pages_per_keyword=pages_per_keyword,
            delay_min=0,
            delay_max=0,
            timeout=10,
            retries=1,
        )

    def test_listing_scope_rejection_never_fetches_detail_and_writes_safe_skip(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("backend")
        detail_url = "https://itviec.com/it-jobs/qa-automation-engineer-example-1234"
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                listing_url: [response(listing_url, '<a href="/it-jobs/qa-automation-engineer-example-1234">QA Automation Engineer</a>')],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            summary = self._crawl(fetcher, data_dir)
            report_path = data_dir / "reports" / "scope_scope_skips.csv"

            self.assertNotIn(detail_url, fetcher.calls)
            self.assertEqual(summary.saved_records, 0)
            with report_path.open(encoding="utf-8-sig", newline="") as report:
                rows = list(csv.DictReader(report))
            self.assertEqual(rows[0]["phase"], "listing")
            self.assertNotIn("html", rows[0])
            self.assertNotIn("visible_text", rows[0])

    def test_detail_scope_rejection_never_writes_raw_evidence(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("backend")
        detail_url = "https://itviec.com/it-jobs/backend-engineer-example-1234"
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                listing_url: [response(listing_url, '<a href="/it-jobs/backend-engineer-example-1234">Backend Engineer</a>')],
                detail_url: [
                    response(
                        detail_url,
                        '<script type="application/ld+json">{"@type":"JobPosting","title":"QA Automation Engineer"}</script><h1>Backend Engineer</h1>',
                    )
                ],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            summary = self._crawl(fetcher, data_dir)
            raw_path = data_dir / "raw" / "itviec" / "scope.jsonl"

            self.assertEqual(summary.saved_records, 0)
            self.assertFalse(raw_path.exists())

    def test_accepted_detail_preserves_scope_metadata_and_redacts_contact_data(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("backend")
        detail_url = "https://itviec.com/it-jobs/backend-engineer-example-1234"
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                listing_url: [response(listing_url, '<a href="/it-jobs/backend-engineer-example-1234">Backend Engineer</a>')],
                detail_url: [
                    response(
                        detail_url,
                        '<script type="application/ld+json">{"@type":"JobPosting","title":"Frontend Developer"}</script><h1>Backend Engineer</h1>Email recruiter@example.com or call +84 912 345 678.</p>',
                    )
                ],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            summary = self._crawl(fetcher, data_dir)
            records = list(read_jsonl(data_dir / "raw" / "itviec" / "scope.jsonl"))

            self.assertEqual(summary.saved_records, 1)
            self.assertEqual(records[0]["listing_title"], "Backend Engineer")
            self.assertEqual(records[0]["detail_title"], "Frontend Developer")
            self.assertEqual(records[0]["scope_status"], "accepted")
            self.assertEqual(records[0]["job_family"], "frontend")
            self.assertNotIn("recruiter@example.com", records[0]["html"])
            self.assertNotIn("+84 912 345 678", records[0]["visible_text"])
            processed_jsonl, _ = write_processed(
                [parse_raw_record(records[0])],
                data_dir / "processed" / "scope_clean",
            )
            processed = list(read_jsonl(processed_jsonl))[0]
            self.assertEqual(processed["listing_title"], "Backend Engineer")
            self.assertEqual(processed["detail_title"], "Frontend Developer")
            self.assertEqual(processed["job_family"], "frontend")

    def test_detail_request_budget_counts_retries_globally(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("backend")
        first_detail = "https://itviec.com/it-jobs/backend-engineer-one-1234"
        second_detail = "https://itviec.com/it-jobs/backend-engineer-two-1234"
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                listing_url: [
                    response(
                        listing_url,
                        '<a href="/it-jobs/backend-engineer-one-1234">Backend Engineer</a><a href="/it-jobs/backend-engineer-two-1234">Backend Engineer</a>',
                    )
                ],
                first_detail: [RuntimeError("temporary failure")],
                second_detail: [response(second_detail, '<h1>Backend Engineer</h1>')],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            summary = self._crawl(fetcher, Path(tmpdir) / "data")

            detail_calls = [url for url in fetcher.calls if url in {first_detail, second_detail}]
            self.assertEqual(summary.detail_requests, 2)
            self.assertEqual(detail_calls, [first_detail, first_detail])

    def test_block_challenge_with_http_error_stops_the_source(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("backend")
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                listing_url: [response(listing_url, "<title>Attention Required! | Cloudflare</title>", status=403)],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            summary = self._crawl(fetcher, Path(tmpdir) / "data")

            self.assertEqual(summary.status, "blocked")
            self.assertEqual(summary.saved_records, 0)

    def test_rate_limited_detail_response_stops_the_source_without_fetching_later_details(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("backend")
        first_detail = "https://itviec.com/it-jobs/backend-engineer-one-1234"
        second_detail = "https://itviec.com/it-jobs/backend-engineer-two-1234"
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                listing_url: [
                    response(
                        listing_url,
                        '<a href="/it-jobs/backend-engineer-one-1234">Backend Engineer</a><a href="/it-jobs/backend-engineer-two-1234">Backend Engineer</a>',
                    )
                ],
                first_detail: [response(first_detail, "Too many requests", status=429)],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            summary = self._crawl(fetcher, Path(tmpdir) / "data")

            self.assertEqual(summary.status, "blocked")
            self.assertNotIn(second_detail, fetcher.calls)

    def test_existing_raw_run_id_is_rejected_before_any_fetch(self) -> None:
        source = ITviecSource()
        listing_url = source.initial_listing_url("backend")
        detail_url = "https://itviec.com/it-jobs/backend-engineer-example-1234"
        first_fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                listing_url: [response(listing_url, '<a href="/it-jobs/backend-engineer-example-1234">Backend Engineer</a>')],
                detail_url: [response(detail_url, "<h1>Backend Engineer</h1>")],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            self._crawl(first_fetcher, data_dir, run_id="immutable")
            second_fetcher = RecordingFetcher({})

            with self.assertRaises(FileExistsError):
                self._crawl(second_fetcher, data_dir, run_id="immutable")
            self.assertEqual(second_fetcher.calls, [])

    def test_listing_traversal_records_natural_end_after_the_last_page(self) -> None:
        source = ITviecSource()
        first_listing = source.initial_listing_url("backend")
        second_listing = "https://itviec.com/it-jobs/backend?page=2"
        first_detail = "https://itviec.com/it-jobs/backend-engineer-one-1234"
        second_detail = "https://itviec.com/it-jobs/backend-engineer-two-1234"
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                first_listing: [
                    response(
                        first_listing,
                        '<a href="/it-jobs/backend-engineer-one-1234">Backend Engineer</a><a href="?page=2" rel="next">Next</a>',
                    )
                ],
                second_listing: [response(second_listing, '<a href="/it-jobs/backend-engineer-two-1234">Backend Engineer</a>')],
                first_detail: [response(first_detail, "<h1>Backend Engineer</h1>")],
                second_detail: [response(second_detail, "<h1>Backend Engineer</h1>")],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            summary = self._crawl(fetcher, data_dir, pages_per_keyword=2)
            with (data_dir / "runs.csv").open(encoding="utf-8-sig", newline="") as run_file:
                run_rows = list(csv.DictReader(run_file))

            self.assertEqual(summary.listing_pages_requested, 2)
            self.assertEqual(summary.pagination_end_reason, "natural_end")
            self.assertEqual(run_rows[0]["pagination_end_reason"], "natural_end")
            self.assertEqual(fetcher.calls[:3], ["https://itviec.com/robots.txt", first_listing, second_listing])

    def test_listing_page_cap_prevents_requesting_the_next_page(self) -> None:
        source = ITviecSource()
        first_listing = source.initial_listing_url("backend")
        second_listing = "https://itviec.com/it-jobs/backend?page=2"
        fetcher = RecordingFetcher(
            {
                "https://itviec.com/robots.txt": [response("https://itviec.com/robots.txt", "User-agent: *\nAllow: /")],
                first_listing: [response(first_listing, '<a href="?page=2" rel="next">Next</a>')],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            summary = self._crawl(fetcher, Path(tmpdir) / "data", pages_per_keyword=1)

            self.assertEqual(summary.listing_pages_requested, 1)
            self.assertEqual(summary.pagination_end_reason, "page_cap")
            self.assertNotIn(second_listing, fetcher.calls)


class VietnamWorksScopeCrawlTests(unittest.TestCase):
    def test_jsonld_array_detail_title_is_saved_without_h1(self) -> None:
        source = VietnamWorksSource()
        listing_url = source.initial_listing_url("it-category")
        detail_url = "https://www.vietnamworks.com/lap-trinh-vien-android-2072979-jv"
        detail_html = (FIXTURES / "vietnamworks_detail_jsonld_array.html").read_text(encoding="utf-8")
        fetcher = RecordingFetcher(
            {
                "https://www.vietnamworks.com/robots.txt": [
                    response("https://www.vietnamworks.com/robots.txt", "User-agent: *\nAllow: /")
                ],
                listing_url: [response(listing_url, '<a href="/lap-trinh-vien-android-2072979-jv">Lập Trình Viên Android</a>')],
                detail_url: [response(detail_url, detail_html)],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir) / "data"
            summary = crawl_source(
                source=source,
                fetcher=fetcher,
                data_dir=data_dir,
                run_id="vietnamworks-array-title",
                limit=1,
                keywords=["it-category"],
                pages_per_keyword=1,
                delay_min=0,
                delay_max=0,
                timeout=10,
                retries=0,
            )
            records = list(read_jsonl(data_dir / "raw" / "vietnamworks" / "vietnamworks-array-title.jsonl"))

        self.assertEqual(summary.saved_records, 1)
        self.assertEqual(records[0]["detail_title"], "Lập Trình Viên Android")


if __name__ == "__main__":
    unittest.main()
