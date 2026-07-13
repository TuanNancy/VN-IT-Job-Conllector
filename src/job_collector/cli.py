from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from job_collector.crawling.engine import crawl_source
from job_collector.crawling.fetcher import ScraplingFetcher
from job_collector.crawling.sources import SOURCES
from job_collector.parsing.jobs import parse_raw_jsonl, write_processed
from job_collector.quality.audit import write_quality_report
from job_collector.storage.jsonl import read_jsonl


def _default_run_id(source: str) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{source}_{timestamp}"


def _crawl_command(args: argparse.Namespace) -> None:
    source = SOURCES[args.source]
    run_id = args.run_id or _default_run_id(source.name)
    keywords = args.keywords or list(source.default_keywords)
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
    )
    print(
        f"{summary.source} {summary.status}: saved={summary.saved_records} "
        f"discovered={summary.discovered_urls} output=data/raw/{summary.source}/{run_id}.jsonl"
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Collect public Vietnam IT job postings responsibly.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)

    crawl = commands.add_parser("crawl", help="Crawl one public source into a new raw JSONL run.")
    crawl.add_argument("--source", choices=sorted(SOURCES), required=True)
    crawl.add_argument("--run-id")
    crawl.add_argument("--limit", type=int, default=10)
    crawl.add_argument("--keywords", nargs="*")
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
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.handler(args)
