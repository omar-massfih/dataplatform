# ingest

A sandbox for learning [dlt](https://dlthub.com) (data load tool) — a Python library
for building EL/ELT pipelines that extract from APIs, files, and databases and load
into destinations like DuckDB, BigQuery, Postgres, etc.

## Setup

```sh
python3 -m venv .venv
source .venv/bin/activate        # fish: source .venv/bin/activate.fish
pip install -r requirements.txt
```

## First pipeline

The fastest way to start is `dlt init`, which scaffolds a source + destination for you:

```sh
# scaffold a pipeline from a verified source into a local DuckDB file
dlt init rest_api duckdb
```

Or write one by hand in `pipelines/`. Minimal example:

```python
import dlt

pipeline = dlt.pipeline(
    pipeline_name="quick_start",
    destination="duckdb",
    dataset_name="mydata",
)

data = [{"id": 1, "name": "alice"}, {"id": 2, "name": "bob"}]
load_info = pipeline.run(data, table_name="users")
print(load_info)
```

```sh
python pipelines/quick_start.py
# inspect what landed:
dlt pipeline quick_start show
```

## Notes

- Put pipeline scripts in `pipelines/`.
- Credentials go in `.dlt/secrets.toml` (git-ignored) or env vars — never commit them.
- DuckDB files (`*.duckdb`) and dlt's local state are git-ignored.

## Docs

- Getting started: https://dlthub.com/docs/intro
- Verified sources: https://dlthub.com/docs/dlt-ecosystem/verified-sources
- Destinations: https://dlthub.com/docs/dlt-ecosystem/destinations
