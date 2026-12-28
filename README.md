# Dataplatform

Dataplatform turns data from different source systems into reliable, reusable datasets and reports. Source manifests describe what to ingest. The platform handles how to store, load and track changes, so downstream models can focus on business logic rather than source-specific details.

```mermaid
flowchart LR
    sources[Source systems] --> extract[Extract]
    manifests[Source manifests] --> extract
    extract --> raw[Raw Parquet files]
    raw --> load[Load]
    load --> loaded[Postgres load tables]
    loaded --> transform[Transform]
    transform --> history[Postgres history tables]
    history --> dbt[dbt models]
    dbt --> reports[Superset reports]
    airflow[Airflow orchestration] -.->|Scheduled runs| extract
    airflow -.->|Asset-triggered build| dbt
```

Solid arrows show data flow; dashed arrows show how Airflow controls execution.

## How the repository is organized

| Directory | Responsibility |
| --- | --- |
| [orchestration/](orchestration/) | Generate Airflow DAGs from YAML and coordinate ingestion and dbt runs. |
| [ingestion/](ingestion/) | Bring source data into the warehouse and maintain row history. |
| [transformation/](transformation/) | Use dbt to turn warehouse data into staging models, business marts and reporting datasets. |
| [reporting/](reporting/) | Define Superset dashboards, charts and access in YAML. |

## Why ingestion has three stages

The stages separate acquiring data, loading it into the warehouse and deciding how changes are represented.

- **Extract** keeps source records in append-only Parquet files. Raw storage provides a durable record of what was received, independent of the warehouse.
- **Load** appends new file contents to Postgres and records when they were loaded. Keeping this stage separate lets us retry loading without having to retrieve the data from the source again.
- **Transform** uses the latest loaded row for each primary key to maintain SCD2 history. Each transform run compares the latest loaded value with the current history row. When values change, it closes that version and opens a new one. Intermediate changes loaded between transform runs are not written as history versions. Downstream models can use the versions observed by transform without implementing history tracking themselves.

Each stage has a different responsibility. For example, changing how a source is accessed should not require rewriting business models or dashboards. Retaining raw files also makes it possible to rebuild warehouse layers without fetching the original data again.

## How runs are coordinated

Airflow schedules ingestion for each source and runs dbt after the required ingestion assets have been updated. Both workloads run in Kubernetes pods. Schedules and dependencies are defined in YAML, separately from the code that processes the data. This keeps execution policy out of the ingestion and transformation code.

## From warehouse to reports

dbt owns the business logic and exposes reporting datasets. Superset reads those datasets through a read-only warehouse connection. Keeping reporting definitions in version control makes dashboards reproducible and lets changes be reviewed alongside the models they use.

To add or change a report, edit the YAML in `reporting/config/` and run `uv run --directory reporting python generate.py`. Keep report and chart IDs stable when renaming them. Reports are private by default; to retire a public report, deploy it with `public: false` before removing its definition.

## Engineering approach

[AGENTS.md](AGENTS.md) describes the engineering standards for this repository. Automated checks enforce the rules that can be verified mechanically. Passing those checks is necessary, but it does not replace human judgment about the design.

The aim is to keep the system easy to understand and change. Each module should hide the details that belong to it, expose a simple interface and avoid unnecessary dependencies. Documentation should explain intent, boundaries and design decisions rather than repeat the implementation.
