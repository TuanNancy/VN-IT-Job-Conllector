from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from job_collector.crawling.engine import crawl_source
from job_collector.crawling.fetcher import ScraplingFetcher
from job_collector.crawling.sources import SOURCES
from job_collector.dataset.currency import load_currency_conversion_policy
from job_collector.dataset.legacy import migrate_legacy_records
from job_collector.dataset.model import build_model_dataset, write_model_dataset
from job_collector.parsing.jobs import parse_raw_jsonl, write_processed
from job_collector.parsing.skills import load_skill_taxonomy
from job_collector.quality.audit import write_quality_report
from job_collector.scope import TitleScopeMatcher, load_scope_config
from job_collector.storage.jsonl import read_jsonl


def _default_run_id(source: str) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{source}_{timestamp}"


def _crawl_command(args: argparse.Namespace) -> None:
    source = SOURCES[args.source]
    run_id = args.run_id or _default_run_id(source.name)
    keywords = args.keywords or list(source.default_keywords)
    scope_matcher = TitleScopeMatcher(load_scope_config(args.scope_config))
    summary = crawl_source(
        source=source,
        fetcher=ScraplingFetcher(),
        data_dir=args.data_dir,
        run_id=run_id,
        limit=args.limit,
        keywords=keywords,
        pages_per_keyword=args.pages_per_keyword,
        delay_min=args.delay_min,
        delay_max=args.delay_max,
        timeout=args.timeout,
        retries=args.retries,
        scope_matcher=scope_matcher,
    )
    print(
        f"{summary.source} {summary.status}: saved={summary.saved_records} "
        f"listing_pages={summary.listing_pages_requested} pagination_end={summary.pagination_end_reason} "
        f"discovered={summary.discovered_urls} scope_qualified={summary.scope_qualified} "
        f"detail_requests={summary.detail_requests} "
        f"output={args.data_dir / 'raw' / summary.source / f'{run_id}.jsonl'}"
    )
    if summary.message:
        print(summary.message)


def _parse_command(args: argparse.Namespace) -> None:
    run_id = args.run_id or args.input.stem
    records = parse_raw_jsonl(args.input)
    jsonl_path, csv_path = write_processed(records, args.data_dir / "processed" / f"{run_id}_clean")
    print(f"Parsed {len(records)} records: {jsonl_path}, {csv_path}")


def _audit_command(args: argparse.Namespace) -> None:
    run_id = args.run_id or args.input.stem.removesuffix("_clean")
    report_path = write_quality_report(read_jsonl(args.input), args.data_dir / "reports" / f"{run_id}_quality.csv")
    print(f"Wrote quality report: {report_path}")


def discover_processed_inputs(processed_dir: Path) -> list[Path]:
    if not processed_dir.exists():
        return []
    return sorted(
        path
        for path in processed_dir.glob("*.jsonl")
        if path.name.endswith(("_clean.jsonl", "_migrated.jsonl"))
    )


def _model_command(args: argparse.Namespace) -> None:
    run_id = args.run_id or _default_run_id("model")
    taxonomy = load_skill_taxonomy(args.skill_taxonomy)
    conversion_policy = load_currency_conversion_policy(args.salary_conversion_policy)
    input_paths = args.input or discover_processed_inputs(args.processed_dir or args.data_dir / "processed")
    if not input_paths:
        raise ValueError("No processed JSONL inputs found for the model snapshot")
    records = [record for input_path in input_paths for record in read_jsonl(input_path)]
    dataset = build_model_dataset(records, taxonomy, conversion_policy)
    model_path, audit_path, quality_path = write_model_dataset(dataset, args.data_dir, run_id)
    print(f"Wrote {len(dataset.records)} model rows: {model_path}, {audit_path}, {quality_path}")


def _migrate_legacy_command(args: argparse.Namespace) -> None:
    run_id = args.run_id or _default_run_id("legacy")
    records = [record for input_path in args.input for record in read_jsonl(input_path)]
    unsupported_sources = {
        record.get("source")
        for record in records
        if record.get("source") not in {"itviec", "topcv", "vietnamworks"}
    }
    if unsupported_sources:
        raise ValueError(f"Unsupported legacy sources: {sorted(unsupported_sources)}")
    scope_matcher = TitleScopeMatcher(load_scope_config(args.scope_config))
    taxonomy = load_skill_taxonomy(args.skill_taxonomy)
    migrated = migrate_legacy_records(records, scope_matcher, taxonomy)
    jsonl_path, csv_path = write_processed(migrated, args.data_dir / "processed" / f"{run_id}_migrated")
    quality_path = write_quality_report(migrated, args.data_dir / "reports" / f"{run_id}_migration_quality.csv")
    print(f"Migrated {len(migrated)} records: {jsonl_path}, {csv_path}, {quality_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Collect public Vietnam IT job postings responsibly.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)

    crawl = commands.add_parser("crawl", help="Crawl one public source into a new raw JSONL run.")
    crawl.add_argument("--source", choices=sorted(SOURCES), required=True)
    crawl.add_argument("--run-id")
    crawl.add_argument("--limit", type=int, default=10)
    crawl.add_argument("--keywords", nargs="*")
    crawl.add_argument("--scope-config", type=Path)
    crawl.add_argument("--pages-per-keyword", type=int, default=1)
    crawl.add_argument("--delay-min", type=float, default=2.0)
    crawl.add_argument("--delay-max", type=float, default=4.0)
    crawl.add_argument("--timeout", type=int, default=30)
    crawl.add_argument("--retries", type=int, default=1)
    crawl.set_defaults(handler=_crawl_command)

    parse = commands.add_parser("parse", help="Parse a raw JSONL file into clean JSONL and CSV.")
    parse.add_argument("--input", type=Path, required=True)
    parse.add_argument("--run-id")
    parse.set_defaults(handler=_parse_command)

    audit = commands.add_parser("audit", help="Write a quality report for processed JSONL.")
    audit.add_argument("--input", type=Path, required=True)
    audit.add_argument("--run-id")
    audit.set_defaults(handler=_audit_command)

    model = commands.add_parser("model", help="Build a deduplicated, model-ready salary CSV from processed JSONL files.")
    model.add_argument("--input", type=Path, nargs="+")
    model.add_argument("--processed-dir", type=Path, help="Discover all *_clean.jsonl and *_migrated.jsonl snapshot inputs.")
    model.add_argument("--run-id")
    model.add_argument("--skill-taxonomy", type=Path)
    model.add_argument("--salary-conversion-policy", type=Path)
    model.set_defaults(handler=_model_command)

    migrate = commands.add_parser("migrate-legacy", help="Reclassify old processed ITviec/TopCV/VietnamWorks JSONL into the current schema.")
    migrate.add_argument("--input", type=Path, nargs="+", required=True)
    migrate.add_argument("--run-id")
    migrate.add_argument("--scope-config", type=Path)
    migrate.add_argument("--skill-taxonomy", type=Path)
    migrate.set_defaults(handler=_migrate_legacy_command)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.handler(args)
