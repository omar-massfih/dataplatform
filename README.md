# dataplatform

A small, self-hosted data platform, built to learn how the pieces actually fit
together rather than to be a product. It ingests public Oslo data into Postgres
and organises it as a [medallion architecture](https://en.wikipedia.org/wiki/Data_lakehouse)
— currently landing and bronze.

## The layers

Medallion architecture splits a warehouse into tiers by **how much
interpretation has been applied** to the data. Each tier is derived from the
one before it, so a mistake is fixed by rebuilding forward rather than by
going back to the source.

| Tier | Holds | Shaped by | Here |
|---|---|---|---|
| **landing** | bytes exactly as the source sent them, as Parquet in object storage | nothing | ✅ `ingestion/` |
| **bronze** | landing relocated into Postgres, deduplicated on a natural key | ingestion only | ✅ `ingestion/` |
| **silver** | cleaned, typed, conformed entities | data-quality rules | 🚧 `transformation/` |
| **gold** | aggregates and metrics | the questions being asked | 🚧 `transformation/` |

Four tiers rather than the canonical three, for one specific reason.
**Landing** is Parquet in object storage; every tier above it is SQL in
Postgres, and Postgres cannot read the bucket. So the raw copy has to exist
twice — once where it is cheap to keep forever, once where a query can reach
it. Databricks needs no such split because bronze is a Delta table the query
engine already sees. Put a DuckDB or a Postgres foreign-data wrapper over the
bucket and `landing` collapses back into `bronze`.

**Landing** is a faithful copy of the source. Nothing is cast, filtered,
renamed, joined or deduplicated. The discipline sounds pedantic and earns its
keep the first time a transformation turns out to be wrong: if you cleaned on
the way in, the only copy you have is the cleaned one, and the API that could
have replaced it rate-limits, charges, has changed its schema, or no longer
serves data that old.

Concretely, landing means every dlt resource is `write_disposition: append`
with no `primary_key`. Two consequences that read as bugs and are not:

- **Rows repeat.** `weather` re-requests its whole time window on each run, so
  most rows are re-sent ones. They record what the API answered *that day*.
- **Nothing reads as "current".** A station appears once **per run**.

dlt stamps `_dlt_load_id` on every row (joinable to `_dlt_loads` for the
ingest time), which is what makes the repeats attributable rather than noise.

**Bronze** is that same data in Postgres, with the repeats collapsed on a
natural key — `merge`, not `append`, because a re-fetch carries no new
information and storing it again is cost without meaning. What bronze must not
do is drop a version the source genuinely *changed*: nothing downstream could
recover it, since dbt reads Postgres and the bucket is out of its reach.

Both contracts are enforced, not just documented. `config.py` rejects a
landing layer that sets `write_disposition` to anything but `append` or sets
`primary_key` at all, and rejects a bronze layer that sets `replace` or omits
`primary_key` — before anything runs.

**Silver** is where interpretation starts: reconcile `station_id` arriving as
a string from GBFS and a number from the trip feed, drop trips that never
finished, declare the grain. **Gold** is the tier the questions below actually
want — ridership by hour against weather and holidays. Both are dbt's, in
`transformation/`, which so far has staging views over bronze and no models in
either tier.

## Components

Each component owns its dependencies, its lockfile and its image. Nothing is
shared but the repo, so a tool with awkward pins (dbt is the usual offender)
can't drag the others with it.

```
ingestion/      extract & load — dlt pipelines, API -> Garage -> Postgres
transformation/ transform — dbt models, bronze -> silver -> gold, in Postgres
.github/        CI, path-filtered per component
```

| Component | Status | What it owns |
|---|---|---|
| [`ingestion/`](ingestion/) | working | landing, bronze |
| [`transformation/`](transformation/) | scaffolded | silver, gold |

They are separate components because of what each tool can express, not
tidiness. dlt moves one source into one table and has no join; silver's
defining job — reconciling `station_id` across two feeds — *is* a join. dbt
is SQL in the warehouse, which is that shape exactly.

`transformation/` currently has a parsing dbt project with staging views over
bronze, and no Dockerfile, CI job or orchestration yet.

## The data

Everything lands in one Postgres schema, `oslo`, so the tables are neighbours
and join without ceremony. One fact table and three dimensions — the shape
silver will resolve to:

| Table | Role | Grain in landing | Grain in bronze |
|---|---|---|---|
| `oslo.trips` | fact | one trip, per fetch of its month | one bike trip |
| `oslo.stations` | dimension | one station, per daily run | one station, per version |
| `oslo.weather_observations` | dimension | one hour, per run that saw it | one hour, one station |
| `oslo.public_holidays` | dimension | one date, per yearly run | one date |

Landing grain is always "the source's grain, times the number of runs that
returned it" — the append-only tier showing through. Bronze's `merge` on the
natural key is what collapses it.

One row collapses differently from the rest. `stations` is a **slowly
changing dimension**: merging it on `station_id` alone would keep only the
newest version, so a station that is renamed, moved or resized would overwrite
its own past and a 2025 trip would join to today's name rather than the one in
force when it was ridden. It uses `write_disposition: {disposition: merge,
strategy: scd2}` instead, which keys off `merge_key` and stamps every row with
`_dlt_valid_from` / `_dlt_valid_to`.

So the current station list is `where _dlt_valid_to is null`, and a
point-in-time join is:

```sql
select t.*, s.name
from oslo.trips t
left join oslo.stations s
  on s.station_id = t.start_station_id
 and t.started_at >= s._dlt_valid_from
 and (t.started_at < s._dlt_valid_to or s._dlt_valid_to is null)
```

The other three tables need none of this: trips and weather observations are
immutable events, and a holiday that gets revised is rare enough to accept.

Trips join to stations on `start_station_id`/`end_station_id`, to weather on
the hour of `started_at`, and to holidays on its date. That's enough overlap
to ask real questions of it — how much weather suppresses ridership, whether
commuter and leisure stations behave differently, what a holiday does to a
Tuesday.

See [`ingestion/README.md`](ingestion/README.md) for how each source is
configured and the sharp edges in the data.

## Working in here

```sh
cd ingestion && uv sync && uv run pytest    # per-component; there is no root env
pre-commit install                          # once, from the repo root
```

Deployment targets a k3s cluster configured in a separate `platform` repo;
CI here builds each component's image to ghcr and bumps the tag there.
