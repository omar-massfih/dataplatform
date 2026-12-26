# Dataplatform

This repository builds tables from source manifests. Extract stores the raw files. Load reads those files and appends each row to its table. Transform keeps a history of row versions that downstream models can use.

```mermaid
flowchart LR
    manifests[Source manifests]
    extract[Extract]
    bucket[Raw Parquet files]
    load[Load]
    loadTables[Postgres load tables]
    transform[Transform]
    historyTables[Postgres history tables]
    dbt[dbt models]
    manifests --> extract --> bucket --> load --> loadTables --> transform --> historyTables --> dbt
```

## Why the checks exist

`AGENTS.md` states the engineering standards. Repository checks enforce those standards. You can generate code quickly, so a written rule is not enough. A change is accepted after the checks pass.

Readability matters more when you can generate more code. A human still has to judge whether the design is simple and correct.

Redundant comments lag behind the code. A comment change is a string change, and that change makes review harder. Models use comments as an excuse to take shortcuts. Useful comments explain contracts, constraints, and design decisions that the code alone cannot show.

## How ingestion is split

`ingestion/main.py` runs one or more manifests. Each run loads the manifest, then extracts, loads, and transforms.

Load stamps `loaded_at` in Oslo time. Load skips files that it has already read.

Transform selects the latest loaded row for each primary key. It merges that row with SCD2. The transform table keeps each version of a row. Current rows have an empty `valid_to`. When the values for an existing key change, transform closes the previous version and writes a new current version.

## Add a report

Add a YAML file to `reporting/config/` and run `uv run --directory reporting python generate.py`.
Keep report and chart IDs stable when changing titles, layout, or slugs.
Add a dbt model under `transformation/models/reporting/` if needed and opt it into
the `reporting_reader()` post-hook in `dbt_project.yml` to approve warehouse access.

Reports default to private. To retire a public report, deploy it with
`public: false` before removing the YAML. Superset reapplies the definitions
during startup. Commit persistent dashboard changes to the report YAML.
