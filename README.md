# dataplatform

A small, self-hosted data platform, built to learn how the pieces actually fit
together rather than to be a product. It ingests public Oslo data into Postgres
and organises it as a [medallion architecture](https://en.wikipedia.org/wiki/Data_lakehouse)
— currently bronze and silver.

## The layers

Medallion architecture splits a warehouse into tiers by **how much
interpretation has been applied** to the data. Each tier is derived from the
one before it, so a mistake is fixed by rebuilding forward rather than by
going back to the source.

| Tier | Holds | Shaped by | Here |
|---|---|---|---|
| **bronze** | records exactly as the source sent them, as Parquet in object storage | ingestion only | ✅ `ingestion/` |
| **silver** | cleaned, typed, deduplicated, conformed entities, in Postgres | data-quality rules | ✅ `ingestion/` |
| **gold** | aggregates and metrics | the questions being asked | not started |

**Bronze** is a faithful copy of the source *inside* the warehouse. Nothing is
cast, filtered, renamed, joined or deduplicated. The discipline sounds
pedantic and earns its keep the first time a transformation turns out to be
wrong: if you cleaned on the way in, the only copy you have is the cleaned
one, and the API that could have replaced it rate-limits, charges, has
changed its schema, or no longer serves data that old.

Concretely, here bronze means every dlt resource is `write_disposition:
append` with no `primary_key`. Two consequences that read as bugs and are not:

- **Rows repeat.** `weather` re-requests its whole time window on each run, so
  most rows are re-sent ones. They record what the API answered *that day*.
- **Nothing reads as "current".** `oslo.stations` is one row per station **per
  run**. Getting today's list means
  `distinct on (station_id) … order by _dlt_load_id desc`.

dlt stamps `_dlt_load_id` on every row (joinable to `_dlt_loads` for the
ingest time), which is what makes the repeats attributable rather than noise.

The contract is enforced, not just documented: `config.py` rejects a bronze
pipeline that sets `write_disposition` to anything but `append`, or that sets
`primary_key` at all, before anything runs.

**Silver** is where that gets resolved: deduplicate on natural keys,
reconcile `station_id` arriving as a string from GBFS and a number from the
trip feed, drop trips that never finished. The keys it will need are recorded
in each pipeline's comments in the meantime. **Gold** is the tier the
questions below actually want — ridership by hour against weather and
holidays — and neither exists yet.

## Components

Each component owns its dependencies, its lockfile and its image. Nothing is
shared but the repo, so a tool with awkward pins (dbt is the usual offender)
can't drag the others with it.

```
ingestion/      extract & load — dlt pipelines, API -> Garage -> Postgres
.github/        CI, path-filtered per component
```

| Component | Status | What it owns |
|---|---|---|
| [`ingestion/`](ingestion/) | working | bronze, silver |

## The data

Everything lands in one Postgres schema, `oslo`, so the tables are neighbours
and join without ceremony. One fact table and three dimensions — the shape
silver will resolve to:

| Table | Role | Grain (silver) | Grain today (bronze) |
|---|---|---|---|
| `oslo.trips` | fact | one bike trip | one trip, per fetch of its month |
| `oslo.stations` | dimension | one station | one station, per daily run |
| `oslo.weather_observations` | dimension | one hour, one station | one hour, per run that saw it |
| `oslo.public_holidays` | dimension | one date | one date, per yearly run |

The right-hand column is the append-only tier showing through: bronze grain is
always "the source's grain, times the number of runs that returned it". Dedupe
on the natural key to get the left-hand column.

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
