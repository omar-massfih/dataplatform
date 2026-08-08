# ingestion

The **extract & load** component of this platform: [dlt](https://dlthub.com)
(data load tool) pipelines pulling from APIs into Postgres, producing the bronze layer
(see the [repo README](../README.md)).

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
orchestrator.py runs forever, firing each pipeline on its YAML `schedule` (cron)
sources/        what each `type` selects: its spec + builder, in SOURCE_TYPES
pipelines/      one declarative YAML per pipeline (the actual definitions)
Dockerfile      image used to run the orchestrator in-cluster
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
uv run dlt pipeline holidays show   # inspect what landed
```

New to dlt? `dlt init <source> postgres` scaffolds a verified source to explore.

## Pipelines

Pipelines are **declarative**: each is a YAML file under `pipelines/` describing a
[dlt `rest_api` source](https://dlthub.com/docs/dlt-ecosystem/verified-sources/rest_api/basic),
run by one generic runner — `run.py`. Adding a pipeline (or another location) is
a YAML edit, no new Python.

```sh
uv run python run.py pipelines/holidays.yaml                          # one file, once
uv run python run.py pipelines/holidays.yaml pipelines/bysykkel_stations.yaml   # several, once
uv run python orchestrator.py                                   # every pipeline, on its schedule, forever
```

Every pipeline file declares **exactly one top-level key**, `bronze`, and
`config.py` rejects a file with any other key or with it missing. There is no
flat form and no optional layer, so a reader never has to work out which shape
a given file is.

One file is one pipeline: the API loaded straight into Postgres, with the
resource hints (`table_name`, `write_disposition`, `max_table_nesting`) on the
resource that fetches it.

**Bronze is raw, in the strict sense.** Every resource is
`write_disposition: append`, and nothing casts, filters, renames, joins or
deduplicates. A row in bronze is what the API returned, on the run it was
returned. That is the whole contract, and it is what makes the data
reproducible: any downstream mistake can be fixed by rebuilding from bronze
instead of re-requesting from a source that rate-limits, charges, changes its
schema, or no longer serves data that old.

Two things follow that look like defects and aren't:

- **Duplicates accumulate.** `weather` re-fetches its whole fixed window on
  every run, so most rows repeat. Under `merge` that was silently idempotent;
  appending records it honestly — those rows are evidence of what Frost
  returned that day.
- **Nothing is directly queryable as a current view.** `stations` holds one
  row per station *per run*, not one row per station. Collapsing to "current"
  needs `distinct on (station_id) ... order by _dlt_load_id desc`.

Both are silver's problem, and silver does not exist yet. Deduplication keys
are recorded in each pipeline's comments so the knowledge survives until it
does — `(date, local_name)` for holidays, `(source_id, reference_time)` for
weather, `(started_at, start_station_id, end_station_id)` for trips.

dlt stamps `_dlt_load_id` on every row, joinable to `_dlt_loads` for the
ingest timestamp, so the lineage bronze wants comes for free.

`max_table_nesting: 0` stays, and it is not an exception to the rule: it keeps
a nested array inline exactly as sent. Letting dlt shred it into child tables
joined on ids it regenerates each run would be *more* processing, not less.

**There was a landing layer, and there isn't now.** It wrote each API response
to a Parquet bucket, and bronze read those files back with
`type: filesystem_source`. It bought one real thing: bronze could be reshaped
— change a primary key, fix a type — by re-reading the bucket instead of
re-downloading. For `bysykkel_trips` that is ~264 MB per run, so the saving
was not theoretical.

It cost two pipelines per file, an S3-compatible bucket in every
environment, two credential namespaces for the same bucket, a second builder,
and a `modification_date` incremental whose correctness depended on landing
rewriting files with fresh mtimes. For a repo this size that was more moving
parts than the replay was worth, so it's gone. `git log` has it if it should
come back — the layer key is still called `bronze` and `config.py` still
returns a list of layers, so re-adding one is a config change rather than a
rewrite.

The consequence to know: **a run re-downloads whatever its window covers.**
`weather` re-fetches its whole fixed window every day. `trips` re-fetches
three ~88 MB monthly files, which is why it runs monthly rather than nightly:
a completed month's file never changes, so pulling it every night only ever
produced rows we already had. `merge` used to hide that by making the repeat
idempotent — appending made it visible, and the fetch is what got fixed.

Each pipeline config sets a `type` (selects an entry in `sources/` —
currently only `rest_api`), `pipeline_name`, `destination`,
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
runs also means a typo is caught before any pipeline executes — and under
`orchestrator.py`, at startup rather than whenever the job fires.

Two callers can decide something useful about a `ConfigError`: `main()` turns
it into a message and exit 1 (no traceback — a typo is not a bug report), and
`orchestrator.py` catches it per job so one broken pipeline doesn't unschedule
the others. Its startup is deliberately less forgiving: a malformed config
there means some pipeline would silently never run, so the container
crashloops instead of coming up half-scheduled. `ConfigError` subclasses
`Exception`, not `SystemExit`, precisely so the per-job `except Exception` can
see it.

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
  month of trips are in the current GBFS snapshot). Bronze keeps both as sent
  — a `columns: {station_id: {data_type: bigint}}` hint would make bronze
  disagree with the API — so the join is text-to-bigint and needs a cast
  until silver reconciles them.
- The missing one is the point of the other caveat: `stations` is a live
  snapshot, so historical trips can reference stations that have since been
  decommissioned. Join **left**, or you silently drop trips.

### bysykkel_trips — the fact table

`pipelines/bysykkel_trips.yaml` loads historical trips from
[Oslo Bysykkel's open data](https://oslobysykkel.no/apne-data/historisk). The
monthly files are ~88 MB each.

One resource per month, all writing `table_name: trips` — the month is a
partition of the source URL, not a difference in the records, and routing rows
to a table doesn't reshape them.

It runs **monthly**, not nightly. Each fetch is the whole ~88 MB month file
and a completed month never changes, so a nightly run re-appended ~1M rows it
already had — roughly 300M rows a year of pure repetition. `merge` had made
that invisible by being idempotent.

There's no trip id in the feed, so silver's natural key is composite:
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
  stations with capacity and coordinates, appended daily. Each run records
  the list as it stood that day, so a renamed or removed station stays in the
  history a trip can join to — one row per station *per run*, not one per
  station. `max_table_nesting: 0` keeps `station_area` (a MultiPolygon) as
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

#### weather is the one pipeline needing a credential

Frost authenticates with HTTP basic: your **client id as the username** and an
**empty password**. Registration is free and instant at
[frost.met.no/auth/requestCredentials.html](https://frost.met.no/auth/requestCredentials.html).
dlt's built-in `http_basic` covers it, so the YAML says only `auth: http_basic`
and the value comes from env (`CREDENTIALS__USERNAME`) — nothing secret is
written into a pipeline file. The client *secret* is not used at all: Frost only
needs it for non-public data, and this reads none.

That env var is dlt's **unscoped** credential namespace, so it applies to any
`http_basic` auth in any source. Fine while Frost is the only one; a second
basic-auth source would silently pick up the same values and need scoping.

Note the credential is resolved at **build** time, not just at run time —
which is why `test_shipped_pipeline_builds` sets a dummy one.

Three query parameters do real work:

- `timeresolutions=PT1H` and `levels=default` — without them Frost returns
  every sensor at every resolution. One 3-hour window came back as 606
  observations instead of 9. `default` picks each element's standard sensor
  height (2 m for temperature, 10 m for wind) rather than forcing one height
  on all of them.
- `referencetime=2026-06-01T00:00:00Z/2027-01-01T00:00:00Z` — Frost rejects
  relative windows (`now` and `P30D/now` both 400), so the range is a fixed
  start, where the trip data begins, and an end far enough ahead that it never
  needs touching. The window extends itself as observations arrive, and the
  re-fetched overlap is appended rather than absorbed — silver dedupes it on
  `[source_id, reference_time]`.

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

Postgres is the only destination a shipped pipeline writes to, so that one
variable is all you need. `pipelines/weather.yaml` additionally reads met.no's
Frost API, which authenticates with HTTP basic — client id as the username,
empty password, from `CREDENTIALS__USERNAME` / `CREDENTIALS__PASSWORD`.

No object storage is required any more. While there was a landing layer this
also needed an S3-compatible bucket — [Garage](https://garagehq.deuxfleurs.fr/)
in production, deployed alongside this in the `platform` repo — under two
separate config namespaces for the same bucket
(`DESTINATION__FILESYSTEM__*` for writing, `SOURCES__FILESYSTEM__*` for
reading). Removing the layer removed all of it; `.env.example` keeps the
commented-out block for whenever a bucket comes back.

Where the pipeline runs is `orchestrator.py` (the Dockerfile's default command),
a single long-running process that fires each pipeline on its own `schedule`.
Credentials still come in from outside — e.g. injected from a Kubernetes Secret
into the Deployment running the image.

## Notes

- Declarative pipeline configs go in `pipelines/`; `run.py` runs them once, `orchestrator.py` runs them on schedule.
- Credentials come from env (`DESTINATION__POSTGRES__CREDENTIALS`) — never commit them; `.env` is git-ignored.
- dlt's local working state (`.dlt/pipelines/`) is git-ignored.

## Docs

- Getting started: https://dlthub.com/docs/intro
- Verified sources: https://dlthub.com/docs/dlt-ecosystem/verified-sources
- Destinations: https://dlthub.com/docs/dlt-ecosystem/destinations
