# ingestion

The **extract & load** component of this platform: [dlt](https://dlthub.com)
(data load tool) pipelines pulling from APIs into Postgres, producing the
landing and bronze layers (see the [repo README](../README.md)).

Self-contained — its own `pyproject.toml`, lockfile and image. Every command
below runs **from this directory**.

## Setup

```sh
cd ingestion
uv sync                          # create .venv from uv.lock (runtime + dev groups)
pre-commit install               # from the repo root; ruff lint + format, vulture
```

Run things with `uv run` (no manual venv activation needed), e.g.
`uv run pytest` or `uv run python run.py pipelines/holidays.yaml`.

## Layout

```
run.py          runs a validated pipeline — dispatches on `type`, hands it to dlt
config.py       reads and validates a pipeline YAML (dlt's validate_dict); nothing runs unvalidated
definitions.py  dagster assets/jobs/schedules, built from those YAMLs
sources/        a module per `type` (rest_api, filesystem); paired in SOURCE_TYPES
pipelines/      one declarative YAML per pipeline, plus a .md of its sharp edges
Dockerfile      image used to run the dagster daemon in-cluster
pyproject.toml  this component's own deps — not shared with the rest of the repo
```

CI lives at the repo root (`.github/workflows/`) and is path-filtered to
`ingestion/**`, so a change to another component doesn't rebuild this image.

Lint and tests are **separate CI jobs**, so a lint failure doesn't mask a test
failure. The lint job runs `pre-commit run --all-files` — the same hooks at the
same pinned revs as the local install, so CI can't disagree with what a commit
already passed. Ruff's own defaults are only `E4`/`E7`/`E9`/`F`; the selection
is set explicitly in `pyproject.toml`, where `I` covers import sorting (no
separate isort) and `E` brings in `E402`, which is what makes the `# noqa: E402`
in `tests/` a real suppression rather than an unused directive.

Vulture runs at `--min-confidence=80`. At 60 it flags every `TypedDict` field
in `config.py`: those are read through string keys (`layer["pipeline_name"]`),
so it cannot see the use and never will.

## Quickstart

Point at a Postgres and run the smallest bundled pipeline:

```sh
export DESTINATION__POSTGRES__CREDENTIALS="postgresql://user:pass@localhost:5432/mydb"
uv run python run.py pipelines/holidays.yaml
uv run dlt pipeline holidays_bronze show   # inspect what landed
```

New to dlt? `dlt init <source> postgres` scaffolds a verified source to explore.

## Pipelines

Pipelines are **declarative**: each is a YAML file under `pipelines/` describing
two dlt sources — a
[`rest_api`](https://dlthub.com/docs/dlt-ecosystem/verified-sources/rest_api/basic)
or filesystem one per layer — run by one generic runner, `run.py`. Adding a
pipeline (or another location) is a YAML edit, no new Python.

```sh
uv run python run.py pipelines/holidays.yaml                          # one file, once
uv run python run.py pipelines/holidays.yaml pipelines/bysykkel_stations.yaml   # several, once
uv run dagster dev                                              # dagster UI + daemon, everything on its schedule
```

Every pipeline file declares **exactly two top-level keys** — `landing` and
`bronze` — and `config.py` rejects a file with any other key or with either
missing. There is no flat form and no optional layer, so a reader never has to
work out which shape a given file is.

They are separate pipelines because they cannot share one `dlt.pipeline()`
run: landing writes Parquet files to a bucket, bronze loads a database.

- **`landing`** — `type: rest_api`, `destination: filesystem`. The API's
  response, put in object storage as Parquet.
- **`bronze`** — `type: filesystem_source`, `destination: postgres`. Those
  files read back, deduplicated and typed into the tables you query.

`run.py` runs landing then bronze, in that order, for one-off runs.
`definitions.py` turns each dlt **resource** into a Dagster asset via
`dagster_dlt.dlt_assets`, and declares bronze as depending on landing, so
ordering is an edge in the graph rather than a gap between two cron times.

Keys are `<tier>/<source>/<resource>`, so `holidays` landing is three assets —
one per year listed — feeding one `bronze/holidays/public_holidays`.
Dagster executes dlt itself rather than calling an opaque runner, which is
what surfaces dlt's own load metadata (table name, column schema, dataset) on
each materialisation.

One cost worth knowing: `dagster-dlt` builds every `DltSource` at *definition*
time, and `rest_api_source` resolves `auth: http_basic` eagerly. So merely
loading the definitions needs `weather`'s Frost credential — the UI cannot
draw the graph without it, even though it never runs anything.

That distinction is the reason for Dagster here. The previous scheduler gave
each layer its own cron and separated them by 30 minutes; if landing failed or
overran, bronze fired anyway, found nothing new in the bucket, loaded nothing
and reported success. The failure was silent. Now a failed landing means bronze
does not run at all — checked in
`test_dagster_bronze_depends_on_landing`, and by breaking landing on purpose
and watching bronze never execute.

One job and one schedule per pipeline *file*, taken from the landing layer's
`schedule`. Bronze needs none of its own. `enabled: false` still ships the
schedule but leaves it stopped, so a pipeline is visible in the UI before it
is live.

**Landing is raw, in the strict sense.** Every landing resource is
`write_disposition: append`, and nothing casts, filters, renames, joins or
deduplicates. A row in landing is what the API returned, on the run it was
returned. That is what makes the data reproducible: a downstream mistake is
fixed by rebuilding from the bucket, not by re-requesting from a source that
rate-limits, charges, changes its schema, or no longer serves data that old.
For `bysykkel_trips` that saving is ~264 MB per rebuild.

Two things follow that look like defects and aren't:

- **Duplicates accumulate in the bucket.** `weather` re-fetches its whole
  fixed window on every run, so most rows repeat. They are evidence of what
  Frost returned that day.
- **Landing is not a current view.** `stations` holds one row per station *per
  run*. Bronze is what collapses that — to one row per *version*, since that
  resource is scd2.

**`config.py` enforces both contracts, it does not just document them.** The
two rules are mirror images, and each catches a config dlt itself would accept
and run:

- A layer in `RAW_LAYERS` (`("landing",)`) that sets `write_disposition` to
  anything but `append`, or sets `primary_key` at all, is rejected at parse
  time — in `resource_defaults` as well as on an individual resource. `merge`
  there is not malformed: the pipeline runs and the rows load. It just quietly
  stops being raw, and nothing downstream would notice.
- A layer in `HISTORIZED_LAYERS` (`("bronze",)`) that sets
  `write_disposition: replace`, or declares neither `primary_key` nor
  `merge_key`, is rejected for the opposite reason. `replace` discards every
  row earlier runs loaded, and since dbt reads Postgres and cannot reach the
  bucket, nothing downstream could get them back. A missing key is the quieter
  version: dlt's default is `append`, so the layer would accumulate a fresh
  copy of the source per run while looking like it worked. Either key
  satisfies it, because scd2 uses `merge_key` and a plain merge uses
  `primary_key`. (Per resource only — `filesystem_source`'s spec has no
  `resource_defaults` block for a hint to hide in.)

Rejecting beats silently overriding in both directions: a config that says
`merge` while the runner appends is worse than one that refuses to start.

Bronze's keys are `(date, local_name)` for holidays, `(source_id,
reference_time)` for weather, and `(started_at, start_station_id,
end_station_id)` for trips.

**`stations` is the exception: scd2, not a plain merge.** Merging on
`station_id` alone would keep only the newest version, so a station that is
renamed, moved or resized would overwrite its own past. It declares

```yaml
write_disposition:
  disposition: merge
  strategy: scd2
merge_key: [station_id]
```

`merge_key`, not `primary_key` — scd2 ignores the latter, because a row *hash*
is what decides whether a version is new; the key only scopes which records
get retired. dlt adds `_dlt_valid_from` / `_dlt_valid_to`, so the current list
is `where _dlt_valid_to is null` and a point-in-time join is a `between` on
`started_at`. That resource is also where GBFS's string id is cast to
`bigint`.

Two consequences of how dlt retires records, both intended here. A station
that *changes* gets its old row closed and a new one inserted. A station that
vanishes from the feed entirely stays open — dlt only retires absent records
whose `merge_key` is present in the incoming load, so a station dropping out
is not read as a deletion. That is the right default against an API that could
simply be having a bad morning.

Accepting that dict at all is why `Resource.write_disposition` in
`sources/filesystem.py` is typed `TWriteDispositionConfig` rather than
`TWriteDisposition`: the latter is a Literal of plain strings and cannot
express a strategy. `test_stations_bronze_historises` asserts the hint on the
schema dlt actually computes, since it passes through a TypedDict,
`apply_hints`, and dlt's merge-dict parsing before it means anything — and a
silent drop anywhere along there still looks like a working pipeline.

dlt stamps `_dlt_load_id` on every row, joinable to `_dlt_loads` for the
ingest timestamp, so the lineage landing wants comes for free.

`max_table_nesting: 0` stays, and it is not an exception to the rule: it keeps
a nested array inline exactly as sent. Letting dlt shred it into child tables
joined on ids it regenerates each run would be *more* processing, not less.

**Not dlt's `staging=` parameter.** That looks like the same idea and isn't.
Staging lets a warehouse bulk-`COPY` from object storage during a load: the
files belong to one load package, `truncate_staging_dataset` can wipe them,
and nothing re-reads them. Landing is kept and re-read. It also cannot be used
here regardless: Postgres is not a `SupportsStagingDestination`, so dlt raises
`DestinationLoadingViaStagingNotSupported`.

Landing files are written under a dated layout,
`{table_name}/{YYYY}-{MM}-{DD}/{load_id}.{file_id}.{ext}`, which is why each
bronze `file_glob` carries a `*/` for the date directory. The layout lives in
`config.py` (`LANDING_LAYOUT`) rather than the environment precisely so it
cannot drift from those globs — if it did, bronze would silently match
nothing. dlt permits only `{schema_name}` ahead of `{table_name}`, so the date
nests underneath.

The consequence to know: **a run re-downloads whatever its window covers.**
`weather` re-fetches its whole fixed window every day. `trips` re-fetches
three ~88 MB monthly files, which is why it runs monthly rather than nightly:
a completed month's file never changes, so pulling it every night only ever
produced rows we already had. `merge` used to hide that by making the repeat
idempotent — appending made it visible, and the fetch is what got fixed.

Each pipeline config sets a `type` (selects an entry in `sources/` —
`rest_api` or `filesystem_source`), `pipeline_name`, `destination`,
`dataset_name`, `schedule`, and a `source` block. A few runner-specific
extras:

- **`destination`** sets the dlt destination (`DLT_DESTINATION` overrides it
  for every pipeline in a file — used by the test suite to substitute DuckDB);
  Postgres credentials come from `DESTINATION__POSTGRES__CREDENTIALS`.
- **`schedule`** is a standard 5-field cron expression (e.g. `"*/15 * * * *"`),
  used only by Dagster — `run.py` ignores it. Only the landing layer may set
  it: there is one schedule per file and bronze follows as a dependency, so a
  `schedule` on bronze is rejected rather than left looking meaningful.
- **`enabled: true`** starts the schedule running — it defaults to `false`, so
  a pipeline is visible in the UI but stopped until explicitly enabled.
  Landing only, for the same reason.

Errors follow one rule: **raise where the problem is found, handle only where
there is a valid alternative.** `config.py` validates a whole file up front
and raises `ConfigError`; nothing downstream re-checks, so `run.py` reads a
`Layer` without guarding every access. Validating everything before anything
runs also means a typo is caught before any pipeline executes — and under
Dagster, when the code location loads rather than whenever the schedule fires.

`main()` is the one caller that decides something about a `ConfigError`: it
turns it into a message and exit 1 (no traceback — a typo is not a bug
report). `definitions.py` deliberately catches nothing. A malformed config
there means some pipeline would silently never run, so the whole code location
fails to load rather than coming up half-scheduled with the broken file quietly
absent. `ConfigError` subclasses `Exception`, not `SystemExit`, so Dagster's
own `except Exception` sees it as a failed load — a `BaseException` would sail
straight past and take the daemon down.

Validation splits by who owns the key, but both halves run through the same
validator. The layer envelope is ours, so it's a `TypedDict` checked by dlt's
`validate_dict` — unknown keys are rejected outright, which is what makes a
misspelt `enabld:` an error rather than a setting that silently does nothing.

The `source:` block is dlt's own, so dlt's `validate_dict(RESTAPIConfig, ...)`
is what checks it. This is why the whole file is validated that way rather
than with pydantic: pydantic *will* accept dlt's TypedDicts, but it lets
unknown keys through them — a typo'd `pathh:` or `table_nam:` validates clean.
dlt checks its own shapes properly, including field *values*, so
`write_disposition: mrge` and `columns.<c>.data_type: bigintt` fail too.

That runs at parse time, so a typo anywhere in a pipeline file fails at
startup rather than whenever the job happens to fire.

- **`rest_api`** (`sources/`) takes a `resources:` list. Its `source` block
  is handed to dlt untouched, so everything in it — `client`,
  `resource_defaults`, `endpoint.path`, `params` — is dlt's own
  `rest_api_resources` config, named exactly as dlt names it, and the shaping
  hints (`table_name`, `write_disposition`, `primary_key`, `columns`,
  `max_table_nesting`) are dlt resource hints sitting on the same resource.
  The builder is one line: `SOURCE_TYPES` maps the `type` to
  `rest_api_resources` itself, paired with the spec that validates its
  `source:` block. One entry carries both, so a type cannot be buildable but
  unvalidatable — that split used to raise a bare `KeyError` out of `parse`.
- **`loader_file_format`** overrides the destination's default staging
  format. No shipped pipeline sets it — Postgres's default is what you want. It
  earned its place when landing wrote Parquet to a bucket, and stays supported
  for a destination that needs it.
- **`max_table_nesting: 0`** on a resource with a nested field keeps that
  field inline instead of exploding it. Left alone, dlt normalizes a nested
  list into a *separate child table* joined on `_dlt_parent_id`/`_dlt_id`,
  which for these sources means a table per nested field, keyed on ids dlt
  regenerates each run rather than on anything the API sent.

  With it set, `holidays.types` arrives as one `JSON` column holding
  `["Public"]`, not a `public_holidays__types` child table. Queries unnest it
  — `jsonb_array_elements` in Postgres, `from_json` in DuckDB. The text is
  what the API sent, so nothing is lost; it just isn't shredded for you.

The builder does not inject constant/derived columns onto rows (no `add_fields`-
style mechanism). A resource lands in its own table by default, named after
the resource, so there's usually nothing to stamp rows with to tell them
apart after the fact. Resources may still share one table via `table_name`
when the rows already identify themselves — the monthly trip files do, since
every trip carries its own timestamps and station ids. If a future source's
rows genuinely need a stamped column (the API never echoes back what you
asked for, and you still want them merged into one shared table), that's a
real gap to solve then, not preemptively.

## The Oslo dataset

Every pipeline loads into one Postgres schema, `oslo`, on purpose — the tables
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
  month of trips are in the current GBFS snapshot). Landing keeps both as
  sent — a `columns: {station_id: {data_type: bigint}}` hint there would make
  landing disagree with the API — so the cast happens in bronze, which does
  carry that hint. Reconciling the two id spaces properly is silver's job.
- The missing one is the point of the other caveat: a trip can reference a
  station that is no longer in service. scd2 leaves such a station open rather
  than retiring it, so it keeps the row it had when it last appeared — but one
  id in that month's trips was never in GBFS at all, and no amount of history
  produces a row that was never sent. Join **left**, or you silently drop
  trips.

### Per pipeline

Each pipeline's sharp edges live beside its config, so editing one puts the
other in view:

| Pipeline | Notes |
|---|---|
| `bysykkel_trips` | [`pipelines/bysykkel_trips.md`](pipelines/bysykkel_trips.md) — anonymous bucket listing, the deliberately bounded year glob |
| `bysykkel_stations` | [`pipelines/bysykkel_stations.md`](pipelines/bysykkel_stations.md) — grain per run, `station_id` as string |
| `weather` | [`pipelines/weather.md`](pipelines/weather.md) — the Frost credential, the hardcoded time window |
| `holidays` | [`pipelines/holidays.md`](pipelines/holidays.md) — years listed by hand |

## Credentials

dlt reads the Postgres connection string from the `DESTINATION__POSTGRES__CREDENTIALS`
env var (a libpq DSN) — so nothing here is tied to a specific host, cluster, or
deployment. Point it at any Postgres; see `.env.example`.

`pipelines/weather.yaml` additionally reads met.no's Frost API, which
authenticates with HTTP basic — client id as the username, empty password,
from `CREDENTIALS__USERNAME` / `CREDENTIALS__PASSWORD`.

Landing needs an S3-compatible bucket — [Garage](https://garagehq.deuxfleurs.fr/)
in production, deployed alongside this in the `platform` repo; locally any
S3-compatible endpoint works, including a bare `file://` path, which is how
the test suite runs it. Note the **two separate config namespaces for the same
bucket**: `DESTINATION__FILESYSTEM__*` is landing writing,
`SOURCES__FILESYSTEM__*` is bronze reading.

Where the pipelines run is the Dagster daemon — `dagster-daemon run`, the
Dockerfile's default command — which fires each schedule and queues the runs.
`dagster.yaml` keeps run and event storage in Postgres and caps it at one
concurrent run. Credentials still come in from outside — e.g. injected from a
Kubernetes Secret into the Deployment running the image.

## Notes

- Declarative pipeline configs go in `pipelines/`; `run.py` runs a file once, Dagster runs them on schedule via `definitions.py`.
- Credentials come from env (`DESTINATION__POSTGRES__CREDENTIALS`) — never commit them; `.env` is git-ignored.
- dlt's local working state (`.dlt/pipelines/`) is git-ignored.

## Docs

- Getting started: https://dlthub.com/docs/intro
- Verified sources: https://dlthub.com/docs/dlt-ecosystem/verified-sources
- Destinations: https://dlthub.com/docs/dlt-ecosystem/destinations
