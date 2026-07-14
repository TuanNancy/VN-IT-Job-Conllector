# Local Data Layout

Generated crawl data remains local and is ignored by Git.

```text
raw/<source>/<run_id>.jsonl
processed/<run_id>_clean.jsonl
processed/<run_id>_clean.csv
model/<run_id>_model.csv
reports/<run_id>_quality.csv
reports/<run_id>_scope_skips.csv
reports/<run_id>_model_dedup.csv
reports/<run_id>_model_quality.csv
runs.csv
```

Never modify a raw JSONL file after collection. Regenerate processed files from raw input instead.

`<run_id>_scope_skips.csv` contains only crawl provenance and scope decisions. It never includes HTML, JSON-LD, or visible text.

Processed JSONL/CSV retain listing/detail titles, scope metadata, salary normalization fields, and parse status. Quality reports use only comparable salaries within the same explicit currency and period; they do not convert currencies.

`model/<run_id>_model.csv` is a flat, deduplicated input for the Colab notebook. It contains accepted, comparable VND/monthly source salaries plus USD/monthly salaries converted with the documented fixed policy in `config/salary_conversion.yaml`. Each row retains source-currency and conversion provenance fields; it does not replace immutable raw JSONL.

`reports/<run_id>_model_dedup.csv` is the model audit: it includes excluded inputs with a machine-readable reason, exact URL duplicates, strict cross-source duplicates, and retained rows. `reports/<run_id>_model_quality.csv` aggregates those exclusion reasons. Run `model --processed-dir data/processed` to discover all top-level `*_clean.jsonl` and `*_migrated.jsonl` inputs.
