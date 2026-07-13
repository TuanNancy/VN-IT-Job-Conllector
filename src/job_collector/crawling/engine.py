from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from job_collector.crawling.fetcher import DEFAULT_USER_AGENT, ScraplingFetcher
from job_collector.crawling.html import extract_json_ld, extract_visible_text
from job_collector.crawling.robots import RobotsPolicy
from job_collector.crawling.safety import BlockedPageError, ensure_not_blocked, sleep_between_requests, utc_now
from job_collector.crawling.sources.base import Discovery, SourceAdapter
from job_collector.storage.jsonl import append_csv, append_jsonl, known_urls


RUN_FIELDNAMES = [
    "run_id",
    "source",
    "started_at",
    "finished_at",
    "status",
    "requested_limit",
    "discovered_urls",
    "saved_records",
    "skipped_existing",
    "skipped_disallowed",
    "skipped_invalid",
    "failed_requests",
    "message",
]


@dataclass
class CrawlSummary:
    run_id: str
    source: str
    started_at: str
    requested_limit: int
    discovered_urls: int = 0
    saved_records: int = 0
    skipped_existing: int = 0
    skipped_disallowed: int = 0
    skipped_invalid: int = 0
    failed_requests: int = 0
    status: str = "completed"
    message: str = ""
    finished_at: str = ""


def _content_hash(html: str) -> str:
    return hashlib.sha256(html.encode("utf-8", errors="replace")).hexdigest()


def _validate_run_id(run_id: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", run_id):
        raise ValueError("run_id must contain only letters, numbers, underscores, and hyphens")


def crawl_source(
    *,
    source: SourceAdapter,
    fetcher: ScraplingFetcher,
    data_dir: Path,
    run_id: str,
    limit: int,
    keywords: list[str],
    pages_per_keyword: int,
    delay_min: float,
    delay_max: float,
    timeout: int,
    retries: int,
) -> CrawlSummary:
    _validate_run_id(run_id)
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if pages_per_keyword < 1:
        raise ValueError("pages_per_keyword must be at least 1")
    if retries < 0:
        raise ValueError("retries must not be negative")

    summary = CrawlSummary(
        run_id=run_id,
        source=source.name,
        started_at=utc_now(),
        requested_limit=limit,
    )
    source_raw_dir = data_dir / "raw" / source.name
    output_path = source_raw_dir / f"{run_id}.jsonl"
    seen_urls = known_urls(source_raw_dir)
    robots = RobotsPolicy(source.base_url, DEFAULT_USER_AGENT, fetcher.fetch)
    discoveries: list[Discovery] = []
    discovered_urls: set[str] = set()

    try:
        for keyword in keywords:
            for page_number, listing_url in enumerate(source.listing_urls(keyword, pages_per_keyword), start=1):
                if len(discoveries) >= limit:
                    break
                if not robots.allows(listing_url, timeout):
                    summary.skipped_disallowed += 1
                    continue
                try:
                    listing = fetcher.fetch(listing_url, timeout)
                    if listing.status is not None and listing.status >= 400:
                        summary.failed_requests += 1
                        continue
                    ensure_not_blocked(listing.html, listing_url)
                except BlockedPageError:
                    raise
                except RuntimeError:
                    summary.failed_requests += 1
                    continue

                for detail_url in source.extract_job_urls(listing.html):
                    if detail_url in seen_urls:
                        summary.skipped_existing += 1
                        continue
                    if detail_url in discovered_urls:
                        continue
                    discovered_urls.add(detail_url)
                    discoveries.append(
                        Discovery(
                            url=detail_url,
                            listing_url=listing_url,
                            keyword=keyword,
                            page=page_number,
                        )
                    )
                    if len(discoveries) >= limit:
                        break
                sleep_between_requests(delay_min, delay_max)
            if len(discoveries) >= limit:
                break

        summary.discovered_urls = len(discoveries)
        for discovery in discoveries:
            if not robots.allows(discovery.url, timeout):
                summary.skipped_disallowed += 1
                continue

            response = None
            for attempt in range(retries + 1):
                try:
                    response = fetcher.fetch(discovery.url, timeout)
                    if response.status is not None and response.status >= 400:
                        summary.failed_requests += 1
                        response = None
                        break
                    ensure_not_blocked(response.html, discovery.url)
                    break
                except BlockedPageError:
                    raise
                except RuntimeError:
                    if attempt == retries:
                        summary.failed_requests += 1

            if response is None:
                sleep_between_requests(delay_min, delay_max)
                continue
            if not source.is_detail_page(discovery.url, response.html):
                summary.skipped_invalid += 1
                sleep_between_requests(delay_min, delay_max)
                continue

            append_jsonl(
                output_path,
                {
                    "source": source.name,
                    "url": discovery.url,
                    "job_id": source.job_id(discovery.url),
                    "fetched_url": response.url,
                    "http_status": response.status,
                    "fetcher": response.fetcher,
                    "scraped_at": utc_now(),
                    "run_id": run_id,
                    "discovered_from_url": discovery.listing_url,
                    "discovered_keyword": discovery.keyword,
                    "discovered_page": discovery.page,
                    "content_hash": _content_hash(response.html),
                    "html": response.html,
                    "json_ld": extract_json_ld(response.html),
                    "visible_text": extract_visible_text(response.html),
                },
            )
            seen_urls.add(discovery.url)
            summary.saved_records += 1
            sleep_between_requests(delay_min, delay_max)
    except BlockedPageError as error:
        summary.status = "blocked"
        summary.message = str(error)
    finally:
        summary.finished_at = utc_now()
        append_csv(data_dir / "runs.csv", asdict(summary), RUN_FIELDNAMES)
    return summary
