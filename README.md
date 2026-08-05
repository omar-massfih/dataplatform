# ingest

A sandbox for learning [dlt](https://dlthub.com) (data load tool) — a Python library
for building EL/ELT pipelines that extract from APIs, files, and databases and load
into destinations like Postgres, BigQuery, Snowflake, etc.

## Setup

```sh
uv sync                          # create .venv from uv.lock (runtime + dev groups)
pre-commit install               # formats Python with ruff on every commit
```

Run things with `uv run` (no manual venv activation needed), e.g.
`uv run pytest` or `uv run python run.py sources/weather.yaml`.

## Layout

```
run.py          generic runner — loads a source YAML, dispatches on `type`, runs dlt
orchestrator.py runs forever, firing each pipeline on its YAML `schedule` (cron)
builders/       one module per source type (rest_api, filesystem_source); in BUILDERS
transforms/     generic, builder-agnostic pipeline stages (silver.py) — not a source type
sources/        one declarative YAML per source (the actual pipeline definitions)
Dockerfile      image used to run the orchestrator in-cluster
.github/        CI — build image → ghcr, then bump the deploying repo's image tag
```

## Quickstart

Point at a Postgres and run the bundled weather source:

```sh
export DESTINATION__POSTGRES__CREDENTIALS="postgresql://user:pass@localhost:5432/mydb"
uv run python run.py sources/weather.yaml
uv run dlt pipeline weather show   # inspect what landed
```

New to dlt? `dlt init <source> postgres` scaffolds a verified source to explore.

## Sources

Sources are **declarative**: each is a YAML file under `sources/` describing a
[dlt `rest_api` source](https://dlthub.com/docs/dlt-ecosystem/verified-sources/rest_api/basic),
run by one generic runner — `run.py`. Adding a source (or another location) is a
YAML edit, no new Python.

```sh
uv run python run.py sources/weather.yaml                       # one file, once
uv run python run.py sources/weather.yaml sources/other.yaml    # several, once
uv run python orchestrator.py                                   # every pipeline, on its schedule, forever
```

A source file is either a single flat pipeline (has `pipeline_name` at the
top level), or one key per **layer** — `landing`/`bronze`/... — each itself
a pipeline config, used when stages genuinely can't share one
`dlt.pipeline()` run (different destinations, e.g. a landing stage writing
files vs. a bronze stage loading a database).
`silver` is a special, non-pipeline key at the same level: a shared cleaning
config a layer opts into with `silver: true` rather than repeating it (see
`transforms/silver.py`'s `attach()` and `run.py`'s `iter_pipelines()`). `run.py` runs
every pipeline in a file, in order; `orchestrator.py` schedules each one as
its own independent job, since layers like this often need different
cadences.

Each pipeline config sets a `type` (selects a builder in `builders/` —
`rest_api` or `filesystem_source`), `pipeline_name`, `destination`,
`dataset_name`, `schedule`, and a `source` block. A few runner-specific
extras:

- **`destination`** sets the dlt destination (`DLT_DESTINATION` overrides it
  for every pipeline in a file — used by the test suite to substitute DuckDB);
  Postgres credentials come from `DESTINATION__POSTGRES__CREDENTIALS`.
- **`schedule`** is a standard 5-field cron expression (e.g. `"*/15 * * * *"`),
  used only by `orchestrator.py` — `run.py` ignores it.
- **`enabled: true`** opts a pipeline into `orchestrator.py` scheduling — it
  defaults to `false`, so a pipeline is skipped until explicitly enabled.
- **`silver`** (`transforms/silver.py`) is builder-agnostic — applied by `run.py` to
  whatever any builder returned, via a
  [`dlt.transformer`](https://dlthub.com/docs/general-usage/resource#process-resources-with-dlttransformer)
  chained onto each resource, in the same run as whichever layer opted in
  (no extra schedule, no re-reading from the destination). A layer sets
  `silver: true` to use the file's shared top-level `silver:` block, or
  `silver: {...}` inline for its own. `table_name` defaults to
  `<resource>_silver` — one silver table *per resource*, not one shared table,
  so multiple resources feeding the same `silver:` config (e.g. one per
  location) land in separate tables rather than colliding into one merged
  table. `require_fields` (dotted paths, e.g.
  `data.instant.details.air_temperature`) drops rows missing them — matched
  against either a still-nested live-API item or an already-flattened one
  read back from a typed file format like parquet, since dlt normalizes
  nested paths into `__`-joined columns at write time for those.
- **`rest_api`**/**`filesystem_source`** (`builders/`) both take a
  `resources:` list plus an optional `resource_defaults:` merged into each
  entry — same convention, different builder. `rest_api`'s `resources` are
  dlt `rest_api_resources` endpoint configs (`endpoint.path`, `params`, ...).
  `filesystem_source` (`builders/filesystem_source.py`) reads files back from
  a bucket via dlt's [`filesystem` verified source](https://dlthub.com/docs/dlt-ecosystem/verified-sources/filesystem)
  (`sources.filesystem.filesystem() | read_parquet()` — parquet only, no
  other format supported); each resource takes `name`, `file_glob`, and the
  usual `table_name`/`write_disposition`/`primary_key` hints. Reads from
  `SOURCES__FILESYSTEM__*` env vars — a **different config namespace** than a
  `destination: filesystem` pipeline's `DESTINATION__FILESYSTEM__*`, even
  when both point at the same bucket. File listing is incremental on
  `modification_date` — each run only sees files newer than the last run's
  max, not a full re-scan of the bucket every time. dlt persists that cursor
  to the destination (part of pipeline state, alongside `_dlt_loads`), so it
  survives a pod restart correctly.
- **`loader_file_format`** on a pipeline (e.g. `parquet`) overrides the
  destination's default file format (`filesystem`'s default is `jsonl`).
  `landing` sets this to `parquet` — real columnar files in the bucket, not
  just gzipped JSON lines — which needs the `dlt[parquet]` extra (pyarrow).

Neither builder injects constant/derived columns onto rows (no `add_fields`-
style mechanism) — each resource loads into its own table, named after the
resource, so there's never a need to stamp rows with something to tell them
apart after the fact. If a future source's rows genuinely need it (the API
never echoes back what you asked for, and you still want them merged into
one shared table), that's a real gap to solve then, not preemptively.

### weather — met.no locationforecast

`sources/weather.yaml` loads the hourly forecast for Oslo and Lørenskog from the
[Norwegian Meteorological Institute](https://api.met.no/weatherapi/locationforecast/2.0/documentation).
It's a two-layer file — `landing` and `bronze` — plus a shared `silver:`
block, demonstrating a real landing-zone path rather than a direct load:

1. **`landing`** (`pipeline_name: weather_landing`) — API → `destination:
   filesystem`, two resources (`oslo`, `lorenskog`), landing every fetch
   as-is (`write_disposition: append`, no dedup, `loader_file_format:
   parquet`) into an S3-compatible bucket — each resource's own name is its
   path (`weather/oslo/...`, `weather/lorenskog/...`), so the two locations
   are already separated at the file level. Nothing reaches Postgres from
   this pipeline.
2. **`bronze`** (`pipeline_name: weather`) — `type: filesystem_source`, one
   resource per location, each reading `landing`'s files back
   (`file_glob: "weather/oslo/*.parquet"` etc.) and merging into its own
   table (`met_no.oslo`, `met_no.lorenskog`) on `time` — these Postgres
   tables *are* bronze; nothing hits the API a second time to produce
   redundant ones. Scheduled a few minutes after `landing` so files exist
   first. `silver: true` cleans each (same run) into its own
   `<resource>_silver` table (`oslo_silver`, `lorenskog_silver`), dropping
   rows missing an air temperature reading.

Every table here is scoped to one location by construction (its name), not
by a `location` column — met.no's response never tells you which lat/lon you
asked for (each `properties.timeseries` item is just `{time, data}`), so
rather than re-attaching that context onto every row, each location simply
gets its own file path, its own bronze table, and its own silver table all
the way through. No resource here shares a table with another, so there's
nothing to distinguish rows by after the fact.

See `DESTINATION__FILESYSTEM__*`/`SOURCES__FILESYSTEM__*` under Credentials
for what backs the bucket.

met.no's Terms of Service require a **unique, identifying `User-Agent`** (set
in the YAML `client.headers`) — requests without one get `403`. This source
always does a **full extract** — met.no has no cursor/`since` param, it just
returns the current rolling forecast window every call — so `merge` is doing
all the work of keeping `time` from duplicating.

## Credentials

dlt reads the Postgres connection string from the `DESTINATION__POSTGRES__CREDENTIALS`
env var (a libpq DSN) — so nothing here is tied to a specific host, cluster, or
deployment. Point it at any Postgres; see `.env.example`.

The landing/bronze pipelines need an S3-compatible bucket, configured the same
env-var way — but note the **two separate namespaces** for the same bucket:

- `DESTINATION__FILESYSTEM__BUCKET_URL` / `..._CREDENTIALS__AWS_ACCESS_KEY_ID` /
  `..._AWS_SECRET_ACCESS_KEY` / `..._ENDPOINT_URL` — for `landing`
  (writing, `destination: filesystem`).
- `SOURCES__FILESYSTEM__BUCKET_URL` / `..._CREDENTIALS__AWS_ACCESS_KEY_ID` /
  `..._AWS_SECRET_ACCESS_KEY` / `..._ENDPOINT_URL` — for `bronze`
  (reading, `type: filesystem_source`).

In production this points at [Garage](https://garagehq.deuxfleurs.fr/), a
self-hosted S3-compatible store deployed alongside this in the `platform`
repo — not MinIO (dropped: community concerns about its direction) and not
Helm (this cluster's Flux setup has no confirmed `helm-controller`, and every
other app here is raw YAML + Kustomize). Locally, any S3-compatible endpoint
works, including a bare `file://` path — no bucket/server needed at all (see
`tests/fixtures/weather_landing_raw.yaml`, which the test suite uses this way).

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
