# Local Data Layout

Generated crawl data remains local and is ignored by Git.

```text
raw/<source>/<run_id>.jsonl
processed/<run_id>_clean.jsonl
processed/<run_id>_clean.csv
reports/<run_id>_quality.csv
runs.csv
```

Never modify a raw JSONL file after collection. Regenerate processed files from raw input instead.
