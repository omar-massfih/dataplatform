# ingestion

The **extract & load** component of this platform: [dlt](https://dlthub.com)
(data load tool) pipelines pulling from APIs and files into Postgres, producing
the landing and bronze layers (see the [repo README](../README.md)).

Self-contained — its own `pyproject.toml`, lockfile and image. Every command
below runs **from this directory**.

## Setup

```sh
cd ingestion
uv sync                          # create .venv from uv.lock (runtime + dev groups)
pre-commit install               # from the repo root; formats Python with ruff
```

Run things with `uv run` (no manual venv activation needed), e.g.
`uv run pytest` or `uv run python run.py sources/holidays.yaml`.

## Layout

```
run.py          runs a validated pipeline — dispatches on `type`, hands it to dlt
config.py       reads and validates a source YAML (pydantic); nothing runs unvalidated
orchestrator.py runs forever, firing each pipeline on its YAML `schedule` (cron)
builders/       one module per source type (rest_api, filesystem_source); in BUILDERS
sources/        one declarative YAML per source (the actual pipeline definitions)
Dockerfile      image used to run the orchestrator in-cluster
pyproject.toml  this component's own deps — not shared with the rest of the repo
```

CI lives at the repo root (`.github/workflows/`) and is path-filtered to
`ingestion/**`, so a change to another component doesn't rebuild this image.

## Quickstart

Point at a Postgres and run the smallest bundled source:

```sh
export DESTINATION__POSTGRES__CREDENTIALS="postgresql://user:pass@localhost:5432/mydb"
uv run python run.py sources/holidays.yaml
uv run dlt pipeline holidays show   # inspect what landed
```

New to dlt? `dlt init <source> postgres` scaffolds a verified source to explore.

## Sources

Sources are **declarative**: each is a YAML file under `sources/` describing a
[dlt `rest_api` source](https://dlthub.com/docs/dlt-ecosystem/verified-sources/rest_api/basic),
run by one generic runner — `run.py`. Adding a source (or another location) is a
YAML edit, no new Python.

```sh
uv run python run.py sources/holidays.yaml                          # one file, once
uv run python run.py sources/holidays.yaml sources/bysykkel_stations.yaml   # several, once
uv run python orchestrator.py                                   # every pipeline, on its schedule, forever
```

Every source file declares **exactly two top-level keys** — `landing` and
`bronze` — and `config.py` rejects a file with any other key, or with either
missing. There is no flat single-pipeline form and no optional layer, so a
reader never has to work out which shape a given file is.

Both are full pipeline configs. They're separate pipelines because they can't
share one `dlt.pipeline()` run: landing writes files to a bucket, bronze loads
a database. **Landing keeps the data as close to raw as it arrived** — no type
casts, no reshaping, no dropped fields. All of that belongs to bronze, so what
lands is exactly what the API returned.

**It is the last fetch, not an archive.** Every landing resource sets
`write_disposition: replace`, which truncates the table directory on each run:
the bucket holds one current snapshot, not a record of what a source said over
time. That is enough to replay *bronze* — change a primary key, fix a type,
re-read the files without going back to the source — but it will not tell you
what a station looked like last week. Making it a real archive would mean
`append`, a dated layout so files don't collide, and a retention sweep you
write yourself: dlt has no retention for the filesystem destination, and
`max_state_files` governs dlt's own state files, not loaded data.

`run.py` runs landing then bronze, in that order; `orchestrator.py` schedules
each as its own independent job, since the two need different cadences —
bronze is scheduled after landing so the files exist.

**Not dlt's `staging=` parameter.** That looks like the same idea and isn't.
Staging lets a warehouse bulk-`COPY` from object storage during a load: the
files belong to one load package, `truncate_staging_dataset` can wipe them,
and nothing re-reads them. A landing layer is kept and re-read — you can
reshape bronze and replay from the bucket without re-downloading 88 MB of
trips or re-hitting Frost. It also can't be used here regardless: Postgres is
not a `SupportsStagingDestination`, so dlt raises
`DestinationLoadingViaStagingNotSupported`.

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

Errors follow one rule: **raise where the problem is found, handle only where
there is a valid alternative.** `config.py` validates a whole file up front
and raises `ConfigError`; nothing downstream re-checks, so `run.py` reads a
`Layer` without guarding every access. Validating everything before anything
runs also means a typo in `bronze` is caught before `landing` executes — and
under `orchestrator.py`, at startup rather than whenever the job fires.

Two callers can decide something useful about a `ConfigError`: `main()` turns
it into a message and exit 1 (no traceback — a typo is not a bug report), and
`orchestrator.py` catches it per job so one broken pipeline doesn't unschedule
the others. Its startup is deliberately less forgiving: a malformed config
there means some pipeline would silently never run, so the container
crashloops instead of coming up half-scheduled. `ConfigError` subclasses
`Exception`, not `SystemExit`, precisely so the per-job `except Exception` can
see it.

Validation splits by who owns the key. The layer envelope is ours, so it's
pydantic with `extra="forbid"` — that's what makes a misspelt `enabld:` an
error rather than a setting that silently does nothing, and it's the reason
for the dependency, since dlt doesn't pull pydantic in itself.

The `source:` block belongs to the builder, and for `rest_api` that means
dlt's own `validate_dict(RESTAPIConfig, ...)` rather than pydantic. Pydantic
*will* accept dlt's TypedDicts, but it lets unknown keys through them — a
typo'd `pathh:` or `table_nam:` validates clean. dlt checks its own shapes
properly. `filesystem_source`'s block has no dlt TypedDict (our builder
assembles it), so that one is a pydantic model with `extra="forbid"`.

Both run at parse time, so a typo anywhere in a source fails at startup rather
than whenever the job happens to fire.

- **`rest_api`**/**`filesystem_source`** (`builders/`) both take a
  `resources:` list. `rest_api`'s `source` block is handed to dlt untouched,
  so everything in it — `client`, `resource_defaults`, `endpoint.path`,
  `params` — is dlt's own `rest_api_resources` config, named exactly as dlt
  names it.
  `filesystem_source` (`builders/filesystem_source.py`) reads files back from
  a bucket via dlt's [`filesystem` verified source](https://dlthub.com/docs/dlt-ecosystem/verified-sources/filesystem)
  (`filesystem() | read_parquet()` — parquet only); each resource takes
  `name`, `file_glob` and the shaping hints —
  `table_name`/`write_disposition`/`primary_key`/`columns`/`max_table_nesting`.
  Bronze carries the shaping hints because landing carries none. Reads from
  `SOURCES__FILESYSTEM__*` env vars — a **different config namespace** than a
  `destination: filesystem` pipeline's `DESTINATION__FILESYSTEM__*`, even
  when both point at the same bucket. File listing is incremental on
  `modification_date` — each run only sees files newer than the last run's
  max, not a full re-scan of the bucket every time. dlt persists that cursor
  to the destination (part of pipeline state, alongside `_dlt_loads`), so it
  survives a pod restart correctly.
- **`loader_file_format`** on a pipeline overrides the destination's default
  (`filesystem`'s is jsonl). Every `landing` sets `parquet` — typed and
  columnar, which needs the `dlt[parquet]` extra (pyarrow).

  Pair it with `max_table_nesting: 0` on any landing resource with a nested
  field. Left alone, dlt splits nesting into *separate files* joined on
  `_dlt_parent_id`/`_dlt_id`, and it **regenerates those ids on every landing
  run**, so bronze can't read them back — it warns that you'll hit a NULL
  violation on `_dlt_parent_id`. With nesting kept inline you get one file per
  table and a merge key made of real data.

  The cost is that dlt **serializes a complex column to a JSON string when
  writing parquet**. Not a parquet limitation — it has LIST and STRUCT types,
  and dlt will use them, but only when the input is already Arrow (a
  `rest_api` source yields Python dicts, and `data_type: json` alone doesn't
  change it). So a nested field reaches bronze as JSON text rather than a
  normalized child table, and queries unnest it — `jsonb_array_elements` in
  Postgres, `from_json` in DuckDB. The text is byte-for-byte what the API
  sent, so nothing is lost; it just isn't shredded for you.

Neither builder injects constant/derived columns onto rows (no `add_fields`-
style mechanism). A resource lands in its own table by default, named after
the resource, so there's usually nothing to stamp rows with to tell them
apart after the fact. Resources may still share one table via `table_name`
when the rows already identify themselves — the monthly trip files do, since
every trip carries its own timestamps and station ids. If a future source's
rows genuinely need a stamped column (the API never echoes back what you
asked for, and you still want them merged into one shared table), that's a
real gap to solve then, not preemptively.

## The Oslo dataset

Every source loads into one Postgres schema, `oslo`, on purpose — the tables
are meant to be queried together, and joins are easiest when the inputs are
neighbours. The shape is one fact table and three dimensions.

| Source | Table | Role | Grain |
|---|---|---|---|
| `bysykkel_trips.yaml` | `oslo.trips` | fact | one bike trip |
| `bysykkel_stations.yaml` | `oslo.stations` | dimension | one station |
| `weather.yaml` | `oslo.weather_observations` | dimension | one hour |
| `holidays.yaml` | `oslo.public_holidays` | dimension | one date |

Trips join to stations on `start_station_id`/`end_station_id`, to weather on
the hour of `started_at`, and to holidays on its date. The question that
shape is built to answer: how much does weather suppress ridership, and does
it hit commuter stations differently from leisure ones?

Two things about that join, both found by loading the data rather than by
reading the docs:

- GBFS sends `station_id` as a JSON **string** while the trip feed sends it
  as a **number**. The id spaces do match (268 of 269 station ids seen in one
  month of trips are in the current GBFS snapshot), but without the
  `columns: {station_id: {data_type: bigint}}` hint on
  `bysykkel_stations.yaml` the join would be text-to-bigint and need a cast
  on every query.
- The missing one is the point of the other caveat: `stations` is a live
  snapshot, so historical trips can reference stations that have since been
  decommissioned. Join **left**, or you silently drop trips.

### bysykkel_trips — the fact table

`sources/bysykkel_trips.yaml` loads historical trips from
[Oslo Bysykkel's open data](https://oslobysykkel.no/apne-data/historisk). The
monthly files are ~88 MB each — exactly what a landing zone is for:

1. **`landing`** — API → `destination: filesystem`, one resource per month,
   all writing `table_name: trips` so they share one bucket path
   (`oslo/trips/*.parquet`). `write_disposition: replace`, not `append`:
   each fetch is the *whole* month file, so appending would stack a fresh
   copy of 88 MB into the bucket every run.
2. **`bronze`** — `type: filesystem_source`, one resource globbing those
   files back and merging into `oslo.trips`.

There's no trip id in the feed, so the merge key is composite:
`[started_at, start_station_id, end_station_id]`. `started_at` is
millisecond-precision, so two bikes leaving one station in the same
millisecond for the same destination is the collision you'd need — it doesn't
happen. Note bronze keeps incomplete trips: a row with no `end_station_id`
never finished, and nothing filters those out.

**Months are listed by hand.** There's no index endpoint to discover them
(`data.urbansharing.com/.../trips/v1/` answers the literal string
`placeholder`), and a declarative config can't template "the current month"
into a path. A closed month never changes; only the current one grows. So
the whole set is re-fetched rather than just the newest, and **a new month
needs a line added to the YAML** — otherwise ingestion quietly stops at the
month boundary. That's the one sharp edge in this repo.

### bysykkel_stations, weather, holidays — the dimensions

- **`bysykkel_stations`** reads GBFS `station_information.json` — 268
  stations with capacity and coordinates, merged on `station_id`. It's a live
  snapshot, not history: a moved or renamed station is updated in place, not
  versioned. `max_table_nesting: 0` keeps `station_area` (a MultiPolygon) as
  one JSON column instead of spawning child tables of raw coordinate pairs.
- **`weather`** reads [met.no's Frost API](https://frost.met.no/) — real
  station observations from **SN18700 (Oslo–Blindern)**, ~4 km from the
  bysykkel service area. Not a forecast and not a model, which matters:
  forecast data for hours that already happened is model output, and joining
  it to trips that already happened bakes in a systematic error. See
  [Frost's shape](#frost-returns-nested-observations) below.
- **`holidays`** reads [Nager.Date](https://date.nager.at/) — a dozen rows a
  year, for weekday/holiday effects. Like the trip months, the year sits in
  the path, so a new year is one more line; unlike them the schedule is
  annual, so the cost is trivial.

#### weather is the one source needing a credential

Frost authenticates with HTTP basic: your **client id as the username** and an
**empty password**. Registration is free and instant at
[frost.met.no/auth/requestCredentials.html](https://frost.met.no/auth/requestCredentials.html).
dlt's built-in `http_basic` covers it, so the YAML says only `auth: http_basic`
and the value comes from env (`CREDENTIALS__USERNAME`) — nothing secret is
written into a source file. The client *secret* is not used at all: Frost only
needs it for non-public data, and this reads none.

That env var is dlt's **unscoped** credential namespace, so it applies to any
`http_basic` auth in any source. Fine while Frost is the only one; a second
basic-auth source would silently pick up the same values and need scoping.

Note the credential is resolved at **build** time, not just at run time —
which is why `test_shipped_source_builds` sets a dummy one.

Three query parameters do real work:

- `timeresolutions=PT1H` and `levels=default` — without them Frost returns
  every sensor at every resolution. One 3-hour window came back as 606
  observations instead of 9. `default` picks each element's standard sensor
  height (2 m for temperature, 10 m for wind) rather than forcing one height
  on all of them.
- `referencetime=2026-06-01T00:00:00Z/2027-01-01T00:00:00Z` — Frost rejects
  relative windows (`now` and `P30D/now` both 400), so the range is a fixed
  start, where the trip data begins, and an end far enough ahead that it never
  needs touching. The window extends itself as observations arrive; `merge` on
  `[source_id, reference_time]` absorbs the re-fetched overlap.

#### Frost nests its readings

Each Frost item is one timestamp carrying an array of readings. Landing keeps
that array inline (`max_table_nesting: 0`), and parquet stores it as JSON
text, so bronze is one table with one JSON column:

```
oslo.weather_observations   1628 rows
  source_id       VARCHAR
  reference_time  TIMESTAMP WITH TIME ZONE
  observations    VARCHAR      -- JSON, verbatim from Frost
```

Read it as a wide hourly row by unnesting:

```sql
select reference_time,
       max(case when j->>'$.elementId' = 'air_temperature' then j->>'$.value' end) as temp_c,
       max(case when j->>'$.elementId' = 'wind_speed'      then j->>'$.value' end) as wind_ms
from oslo.weather_observations, unnest(from_json(observations, '["JSON"]')) as t(j)
group by 1
```

`qualityCode` rides along inside that JSON, so a query can filter on
observation quality — something a modelled source can't offer at all.

## Credentials

dlt reads the Postgres connection string from the `DESTINATION__POSTGRES__CREDENTIALS`
env var (a libpq DSN) — so nothing here is tied to a specific host, cluster, or
deployment. Point it at any Postgres; see `.env.example`.

`bysykkel_trips`'s landing/bronze pipelines need an S3-compatible bucket, configured the same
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
`tests/fixtures/holidays_landing_bronze.yaml`, which the test suite uses this way).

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
