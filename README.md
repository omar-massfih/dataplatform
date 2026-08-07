# dataplatform

A small, self-hosted data platform, built to learn how the pieces actually fit
together rather than to be a product. It ingests public Oslo data into Postgres
and organises it as a [medallion architecture](https://en.wikipedia.org/wiki/Data_lakehouse)
— currently bronze and silver.

## Components

Each component owns its dependencies, its lockfile and its image. Nothing is
shared but the repo, so a tool with awkward pins (dbt is the usual offender)
can't drag the others with it.

```
ingestion/      extract & load — dlt pipelines, API/file -> Postgres (bronze + silver)
.github/        CI, path-filtered per component
```

| Component | Status | What it owns |
|---|---|---|
| [`ingestion/`](ingestion/) | working | landing, bronze, silver |

## The data

Everything lands in one Postgres schema, `oslo`, so the tables are neighbours
and join without ceremony. One fact table and three dimensions:

| Table | Role | Grain |
|---|---|---|
| `oslo.trips` | fact | one bike trip |
| `oslo.stations` | dimension | one station |
| `oslo.weather_observations` | dimension | one hour, one station |
| `oslo.public_holidays` | dimension | one date |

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
