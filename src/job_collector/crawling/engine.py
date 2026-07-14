from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from job_collector.crawling.fetcher import DEFAULT_USER_AGENT, ScraplingFetcher
from job_collector.crawling.html import extract_first_h1, extract_json_ld, extract_visible_text, iter_json_ld_dicts
from job_collector.crawling.robots import RobotsPolicy
from job_collector.crawling.safety import (
    BlockedPageError,
    ensure_not_blocked,
    redact_contact_data,
    sleep_between_requests,
    utc_now,
)
from job_collector.crawling.sources.base import Discovery, SourceAdapter
from job_collector.scope import ScopeDecision, TitleScopeMatcher, load_scope_config
from job_collector.storage.jsonl import append_csv, append_jsonl, known_urls, write_csv


RUN_FIELDNAMES = [
    "run_id",
    "source",
    "started_at",
    "finished_at",
    "status",
    "requested_limit",
    "listing_pages_requested",
    "pagination_end_reason",
    "discovered_urls",
    "scope_qualified",
    "detail_requests",
    "saved_records",
    "skipped_existing",
    "skipped_disallowed",
    "skipped_invalid",
    "failed_requests",
    "message",
]

SCOPE_SKIP_FIELDNAMES = [
    "run_id",
    "source",
    "url",
    "listing_url",
    "listing_title",
    "detail_title",
    "phase",
    "scope_status",
    "job_family",
    "matched_patterns",
    "rejection_reason",
    "title_scope_version",
    "occurred_at",
]


@dataclass
class CrawlSummary:
    run_id: str
    source: str
    started_at: str
    requested_limit: int
    listing_pages_requested: int = 0
    pagination_end_reason: str = "not_started"
    discovered_urls: int = 0
    scope_qualified: int = 0
    detail_requests: int = 0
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


def _is_successful_response_status(status: int | None) -> bool:
    return status is not None and 200 <= status < 300


def _ensure_not_rate_limited(status: int | None, url: str) -> None:
    if status in {403, 429}:
        raise BlockedPageError(f"Source returned HTTP {status}; stopping crawl: {url}")


def _authoritative_detail_title(html: str) -> str | None:
    for candidate in iter_json_ld_dicts(extract_json_ld(html)):
        item_type = candidate.get("@type")
        if item_type != "JobPosting" and not (isinstance(item_type, list) and "JobPosting" in item_type):
            continue
        title = candidate.get("title")
        if isinstance(title, str) and title.strip():
            return " ".join(title.split())
    return extract_first_h1(html)


def _scope_skip_row(
    *,
    run_id: str,
    source: str,
    discovery: Discovery,
    detail_title: str | None,
    phase: str,
    decision: ScopeDecision,
) -> dict[str, object]:
    return {
        "run_id": run_id,
        "source": source,
        "url": discovery.url,
        "listing_url": discovery.listing_url,
        "listing_title": discovery.listing_title,
        "detail_title": detail_title,
        "phase": phase,
        "scope_status": decision.scope_status,
        "job_family": decision.job_family,
        "matched_patterns": list(decision.matched_patterns),
        "rejection_reason": decision.rejection_reason,
        "title_scope_version": decision.title_scope_version,
        "occurred_at": utc_now(),
    }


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
    scope_matcher: TitleScopeMatcher | None = None,
) -> CrawlSummary:
    _validate_run_id(run_id)
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if pages_per_keyword < 1:
        raise ValueError("pages_per_keyword must be at least 1")
    if retries < 0:
        raise ValueError("retries must not be negative")
    if delay_min < 0 or delay_max < delay_min:
        raise ValueError("Delay values must be non-negative and delay_max must be at least delay_min")

    summary = CrawlSummary(
        run_id=run_id,
        source=source.name,
        started_at=utc_now(),
        requested_limit=limit,
    )
    source_raw_dir = data_dir / "raw" / source.name
    output_path = source_raw_dir / f"{run_id}.jsonl"
    if output_path.exists():
        raise FileExistsError(f"Raw run already exists and must remain immutable: {output_path}")
    seen_urls = known_urls(source_raw_dir, source.normalize_job_url)
    # Legacy processed runs may predate raw-record retention. Avoid refetching
    # their canonical URLs while preserving raw JSONL immutability.
    seen_urls.update(known_urls(data_dir / "processed", source.normalize_job_url))
    robots = RobotsPolicy(source.base_url, DEFAULT_USER_AGENT, fetcher.fetch)
    matcher = scope_matcher or TitleScopeMatcher(load_scope_config())
    discoveries: list[Discovery] = []
    discovered_urls: set[str] = set()
    scope_skips: list[dict[str, object]] = []

    listing_failed = False
    page_cap_reached = False
    try:
        for keyword in keywords:
            listing_url = source.initial_listing_url(keyword)
            page_number = 1
            while listing_url:
                if not robots.allows(listing_url, timeout):
                    summary.skipped_disallowed += 1
                    summary.status = "failed"
                    summary.message = f"Robots policy denied listing page: {listing_url}"
                    listing_failed = True
                    break
                try:
                    summary.listing_pages_requested += 1
                    listing = fetcher.fetch(listing_url, timeout)
                    ensure_not_blocked(listing.html, listing_url)
                    _ensure_not_rate_limited(listing.status, listing_url)
                    if not _is_successful_response_status(listing.status):
                        summary.failed_requests += 1
                        summary.status = "failed"
                        summary.message = f"Listing request returned HTTP {listing.status}: {listing_url}"
                        listing_failed = True
                        break
                except BlockedPageError:
                    raise
                except RuntimeError:
                    summary.failed_requests += 1
                    summary.status = "failed"
                    summary.message = f"Listing request failed: {listing_url}"
                    listing_failed = True
                    break

                for candidate in source.extract_listing_candidates(listing.html):
                    detail_url = candidate.url
                    if detail_url in discovered_urls:
                        continue
                    discovered_urls.add(detail_url)
                    summary.discovered_urls += 1
                    if detail_url in seen_urls:
                        summary.skipped_existing += 1
                        continue
                    listing_discovery = Discovery(
                        url=detail_url,
                        listing_url=listing_url,
                        listing_title=candidate.title,
                        keyword=keyword,
                        page=page_number,
                    )
                    listing_scope = matcher.match(candidate.title)
                    if listing_scope.scope_status != "accepted":
                        summary.skipped_invalid += 1
                        scope_skips.append(
                            _scope_skip_row(
                                run_id=run_id,
                                source=source.name,
                                discovery=listing_discovery,
                                detail_title=None,
                                phase="listing",
                                decision=listing_scope,
                            )
                        )
                        continue
                    summary.scope_qualified += 1
                    discoveries.append(listing_discovery)

                next_listing_url = source.next_listing_url(listing_url, listing.html)
                sleep_between_requests(delay_min, delay_max)
                if next_listing_url is None:
                    break
                if page_number >= pages_per_keyword:
                    page_cap_reached = True
                    break
                listing_url = next_listing_url
                page_number += 1
            if listing_failed:
                break

        if listing_failed:
            summary.pagination_end_reason = "failed"
        else:
            summary.pagination_end_reason = "page_cap" if page_cap_reached else "natural_end"

        detail_discoveries = [] if listing_failed else discoveries
        for discovery in detail_discoveries:
            if summary.detail_requests >= limit:
                break
            if not robots.allows(discovery.url, timeout):
                summary.skipped_disallowed += 1
                continue

            response = None
            attempts_remaining = retries + 1
            while attempts_remaining and summary.detail_requests < limit:
                attempts_remaining -= 1
                summary.detail_requests += 1
                try:
                    response = fetcher.fetch(discovery.url, timeout)
                    ensure_not_blocked(response.html, discovery.url)
                    _ensure_not_rate_limited(response.status, discovery.url)
                    if not _is_successful_response_status(response.status):
                        summary.failed_requests += 1
                        response = None
                    break
                except BlockedPageError:
                    raise
                except RuntimeError:
                    summary.failed_requests += 1
                    if attempts_remaining and summary.detail_requests < limit:
                        sleep_between_requests(delay_min, delay_max)

            if response is None:
                sleep_between_requests(delay_min, delay_max)
                continue
            if source.normalize_job_url(response.url) != discovery.url:
                summary.skipped_invalid += 1
                sleep_between_requests(delay_min, delay_max)
                continue

            detail_title = _authoritative_detail_title(response.html)
            detail_scope = matcher.match(detail_title)
            if detail_scope.scope_status != "accepted":
                summary.skipped_invalid += 1
                scope_skips.append(
                    _scope_skip_row(
                        run_id=run_id,
                        source=source.name,
                        discovery=discovery,
                        detail_title=detail_title,
                        phase="detail",
                        decision=detail_scope,
                    )
                )
                sleep_between_requests(delay_min, delay_max)
                continue

            sanitized_html = redact_contact_data(response.html)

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
                    "listing_title": discovery.listing_title,
                    "discovered_keyword": discovery.keyword,
                    "discovered_page": discovery.page,
                    "detail_title": detail_title,
                    "scope_status": detail_scope.scope_status,
                    "job_family": detail_scope.job_family,
                    "matched_patterns": list(detail_scope.matched_patterns),
                    "rejection_reason": detail_scope.rejection_reason,
                    "title_scope_version": detail_scope.title_scope_version,
                    "content_hash": _content_hash(sanitized_html),
                    "html": sanitized_html,
                    "json_ld": extract_json_ld(sanitized_html),
                    "visible_text": extract_visible_text(sanitized_html),
                },
            )
            seen_urls.add(discovery.url)
            summary.saved_records += 1
            sleep_between_requests(delay_min, delay_max)
    except BlockedPageError as error:
        summary.status = "blocked"
        summary.message = str(error)
        summary.pagination_end_reason = "blocked"
    finally:
        summary.finished_at = utc_now()
        write_csv(data_dir / "reports" / f"{run_id}_scope_skips.csv", scope_skips, SCOPE_SKIP_FIELDNAMES)
        append_csv(data_dir / "runs.csv", asdict(summary), RUN_FIELDNAMES)
    return summary
