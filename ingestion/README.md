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
pipelines/      one declarative YAML per pipeline, plus a .md of its sharp edges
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

**`config.py` enforces this, it does not just document it.** A raw layer that
sets `write_disposition` to anything but `append`, or sets `primary_key` at
all, is rejected at parse time — in `resource_defaults` as well as on an
individual resource. Unlike a typo, `merge` here is not malformed: dlt accepts
it, the pipeline runs, the rows load. It just quietly stops being bronze, and
nothing downstream would notice. Rejecting also beats silently overriding —
a config that says `merge` while the runner appends is worse than one that
refuses to start.

It applies to every layer, because every layer is raw. A silver layer would
want exactly these hints, and adding one means making the check conditional.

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
- The missing one is the point of the other caveat: a trip can reference a
  station that is no longer in service. Appending daily means the history has
  it even when the current list doesn't — but a join against "current"
  (`distinct on (station_id) … order by _dlt_load_id desc`) still won't. Join
  **left**, or you silently drop trips.

### Per pipeline

Each pipeline's sharp edges live beside its config, so editing one puts the
other in view:

| Pipeline | Notes |
|---|---|
| `bysykkel_trips` | [`pipelines/bysykkel_trips.md`](pipelines/bysykkel_trips.md) — monthly schedule, months listed by hand |
| `bysykkel_stations` | [`pipelines/bysykkel_stations.md`](pipelines/bysykkel_stations.md) — grain per run, `station_id` as string |
| `weather` | [`pipelines/weather.md`](pipelines/weather.md) — the Frost credential, the hardcoded time window |
| `holidays` | [`pipelines/holidays.md`](pipelines/holidays.md) — years listed by hand |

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
