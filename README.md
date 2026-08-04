# ingest

A sandbox for learning [dlt](https://dlthub.com) (data load tool) — a Python library
for building EL/ELT pipelines that extract from APIs, files, and databases and load
into destinations like Postgres, BigQuery, Snowflake, etc.

## Setup

```sh
python3 -m venv .venv
source .venv/bin/activate        # fish: source .venv/bin/activate.fish
pip install -r requirements.txt -r requirements-dev.txt
pre-commit install               # formats Python with ruff on every commit
```

## Layout

```
run.py          generic runner — loads a source YAML, dispatches on `type`, runs dlt
orchestrator.py runs forever, firing each source on its YAML `schedule` (cron)
builders/       one module per source type (rest_api, …); registered in BUILDERS
sources/        one declarative YAML per source (the actual pipeline definitions)
Dockerfile      image used to run the orchestrator in-cluster
.github/        CI — build image → ghcr, then bump the deploying repo's image tag
```

## Quickstart

Point at a Postgres and run the bundled weather source:

```sh
export DESTINATION__POSTGRES__CREDENTIALS="postgresql://user:pass@localhost:5432/mydb"
python run.py sources/weather.yaml
dlt pipeline weather show          # inspect what landed
```

New to dlt? `dlt init <source> postgres` scaffolds a verified source to explore.

## Sources

Sources are **declarative**: each is a YAML file under `sources/` describing a
[dlt `rest_api` source](https://dlthub.com/docs/dlt-ecosystem/verified-sources/rest_api/basic),
run by one generic runner — `run.py`. Adding a source (or another location) is a
YAML edit, no new Python.

```sh
python run.py sources/weather.yaml                       # one source, once
python run.py sources/weather.yaml sources/other.yaml     # several, once
python orchestrator.py                                    # every sources/*.yaml, on its schedule, forever
```

Each YAML sets a `type` (selects a builder in `builders/` — currently only
`rest_api`), `pipeline_name`, `destination`, `dataset_name`, `schedule`, and a
`source` block (client, `resource_defaults`, `resources`). A few runner-specific
extras:

- **`add_fields`** on a resource injects constant columns the API doesn't return.
- **`destination`** sets the dlt destination (`DLT_DESTINATION` overrides it);
  Postgres credentials come from `DESTINATION__POSTGRES__CREDENTIALS`.
- **`schedule`** is a standard 5-field cron expression (e.g. `"*/15 * * * *"`),
  used only by `orchestrator.py` — `run.py` ignores it.
- **`enabled: true`** opts a source into `orchestrator.py` scheduling — it
  defaults to `false`, so a source is skipped until explicitly enabled.
- **`silver`** (in the `source` block, alongside `resource_defaults`) adds a
  cleaned second table, computed in the same pipeline run via a
  [`dlt.transformer`](https://dlthub.com/docs/general-usage/resource#process-resources-with-dlttransformer)
  chained off each bronze resource — no extra schedule, no re-reading from
  Postgres. `table_name` is required; `require_fields` (dotted paths, e.g.
  `data.instant.details.air_temperature`) drops rows missing them;
  `write_disposition`/`primary_key` default to `resource_defaults`' values.

### weather — met.no locationforecast

`sources/weather.yaml` loads the hourly forecast for Oslo and Lørenskog from the
[Norwegian Meteorological Institute](https://api.met.no/weatherapi/locationforecast/2.0/documentation)
into `met_no.forecast` (bronze), one row per `(location, time)`, merged so
re-runs refresh the forecast in place. It also declares `silver`, so every run
loads a second, cleaned table — `met_no.forecast_silver` — dropping any row
missing an air temperature reading. met.no's Terms of Service require a
**unique, identifying `User-Agent`** (set in the YAML `client.headers`) —
requests without one get `403`.

## Credentials

dlt reads the Postgres connection string from the `DESTINATION__POSTGRES__CREDENTIALS`
env var (a libpq DSN) — so nothing here is tied to a specific host, cluster, or
deployment. Point it at any Postgres; see `.env.example`.

Where the pipeline runs is `orchestrator.py` (the Dockerfile's default command),
a single long-running process that fires each source on its own `schedule`.
Credentials still come in from outside — e.g. injected from a Kubernetes Secret
into the Deployment running the image.

## Notes

- Declarative source configs go in `sources/`; `run.py` runs them once, `orchestrator.py` runs them on schedule.
- Credentials come from env (`DESTINATION__POSTGRES__CREDENTIALS`) — never commit them; `.env` is git-ignored.
- dlt's local working state (`.dlt/pipelines/`) is git-ignored.

## Docs

- Getting started: https://dlthub.com/docs/intro
- Verified sources: https://dlthub.com/docs/dlt-ecosystem/verified-sources
- Destinations: https://dlthub.com/docs/dlt-ecosystem/destinations
