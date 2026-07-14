from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.cli import build_parser, discover_processed_inputs
from job_collector.crawling.engine import CrawlSummary
from job_collector.dataset.model import ModelDataset


class CliTests(unittest.TestCase):
    def test_crawl_loads_the_requested_scope_config(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--data-dir",
                "custom-data",
                "crawl",
                "--source",
                "itviec",
                "--scope-config",
                str(PROJECT_ROOT / "config" / "software_dev_scope.yaml"),
            ]
        )
        summary = CrawlSummary(
            run_id="itviec_test",
            source="itviec",
            started_at="2026-07-14T00:00:00+00:00",
            requested_limit=10,
            finished_at="2026-07-14T00:00:00+00:00",
        )

        with patch("job_collector.cli.crawl_source", return_value=summary) as crawl, patch("builtins.print"):
            args.handler(args)

        matcher = crawl.call_args.kwargs["scope_matcher"]
        self.assertEqual(matcher.match("Backend Engineer").scope_status, "accepted")

    def test_model_command_assembles_all_processed_inputs(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "model",
                "--input",
                "one.jsonl",
                "two.jsonl",
                "--run-id",
                "model_test",
            ]
        )
        dataset = ModelDataset(records=[], dedup_audit=[], quality={})

        with (
            patch("job_collector.cli.read_jsonl", side_effect=[[{"source": "itviec"}], [{"source": "topcv"}]]),
            patch("job_collector.cli.build_model_dataset", return_value=dataset) as build,
            patch("job_collector.cli.write_model_dataset", return_value=(Path("model.csv"), Path("audit.csv"), Path("quality.csv"))),
            patch("builtins.print"),
        ):
            args.handler(args)

        self.assertEqual(len(build.call_args.args[0]), 2)

    def test_model_snapshot_discovers_only_current_processed_run_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            processed_dir = Path(tmpdir)
            for filename in (
                "20260714_topcv_clean.jsonl",
                "20260714_legacy_migrated.jsonl",
                "scratch.jsonl",
            ):
                (processed_dir / filename).write_text("{}\n", encoding="utf-8")

            inputs = discover_processed_inputs(processed_dir)

        self.assertEqual(
            [path.name for path in inputs],
            ["20260714_legacy_migrated.jsonl", "20260714_topcv_clean.jsonl"],
        )

    def test_migrate_legacy_command_reclassifies_supplied_jsonl(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["migrate-legacy", "--input", "legacy.jsonl", "--run-id", "legacy_test"])

        with (
            patch("job_collector.cli.read_jsonl", return_value=[{"source": "topcv"}]),
            patch("job_collector.cli.migrate_legacy_records", return_value=[]) as migrate,
            patch("job_collector.cli.write_processed", return_value=(Path("legacy.jsonl"), Path("legacy.csv"))),
            patch("job_collector.cli.write_quality_report", return_value=Path("quality.csv")),
            patch("builtins.print"),
        ):
            args.handler(args)

        self.assertEqual(len(migrate.call_args.args[0]), 1)


if __name__ == "__main__":
    unittest.main()
