# transformation

The **transform** component: [dbt](https://docs.getdbt.com) models building
the silver and gold tiers out of bronze (see the [repo README](../README.md)).
Everything here is SQL in Postgres — dbt never touches the bucket, and never
calls an API.

Self-contained: its own `pyproject.toml`, lockfile and profile. Every command
below runs **from this directory**.

## Setup

```sh
cd transformation
uv sync
cp .env.example .env      # then edit; set -a && source .env && set +a
uv run dbt debug          # checks the profile and the connection
```

## Layout

```
dbt_project.yml   project config; which directory materialises how, and where
profiles.yml      the connection, from env vars — in-project, not ~/.dbt
models/staging/   one view per bronze table: renames, casts, nothing else
```

No `macros/`. There was a `generate_schema_name` override here to make the
tier names literal (`gold`, not `oslo_gold`); it was removed — see below.

## Why it is a separate component from `ingestion/`

Not taste — capability. `ingestion/` is dlt, which moves one source into one
table and has **no join**. Silver's defining job is cross-source: reconciling
`station_id` arriving as a string from GBFS and a number from the trip feed is
a join, and no dlt config expresses one. dbt is SQL in the warehouse, which is
exactly the shape of that work.

The split also matches the repo's component rule — each owns its dependencies,
lockfile and image, so dbt's famously awkward pins can't drag dlt with them.

## How the medallion tiers map onto dbt's directories

dbt has **more layers than the medallion has tiers**, and conflating them is
the usual source of confusion. dbt's directories organise *code*; medallion
schemas organise *output*.

| dbt directory | Materialisation | Schema in prod | Medallion tier |
|---|---|---|---|
| `models/staging/` | view | `oslo_staging` | — (plumbing) |
| `models/intermediate/` | ephemeral | nothing | — (plumbing) |
| `models/marts/silver/` | table | `oslo_silver` | silver |
| `models/marts/gold/` | table | `oslo_gold` | gold |

Staging is one view per source table doing renames and casts, no joins.
Intermediate is where joins and conformance happen, and is ephemeral — a CTE
inlined into whatever selects from it, with no database object of its own.
Neither is a tier. Only what lands in `oslo_silver` and `oslo_gold` is.

**Only `staging/` exists so far.** The rest of the table is the intended
shape, not a description of what's here.

### Why the schemas are prefixed

dbt's built-in `generate_schema_name` builds a schema as
`<target's schema>_<the model's +schema:>`. So `+schema: gold` under a target
whose schema is `oslo` lands in `oslo_gold`.

This project deliberately **uses that default and nothing else**. An override
that took `+schema:` literally would give the nicer `gold.ridership_by_hour`,
and it was here briefly, but it throws away the target prefix — which is the
only thing separating a local run from production's tables. With one shared
Postgres and no override, pointing `POSTGRES_HOST` at production to debug
something and running `dbt build` rebuilds production from your working copy.
That is one env var away from normal, with no accident-shaped step in it.

So the prefix comes from the target, and the targets differ:

| Target | Schema prefix | Result |
|---|---|---|
| `dev` (default) | `dev`, or `DBT_DEV_SCHEMA` | `dev_staging`, `dev_silver`, `dev_gold` |
| `prod` | `oslo` | `oslo_staging`, `oslo_silver`, `oslo_gold` |

`dev` is the default target, so writing to production takes an explicit
`--target prod`. The cost is four extra characters in a schema name; what it
buys is that the dangerous command is the one you have to type on purpose.

Bronze keeps the bare `oslo` schema, since dlt writes it and none of this
applies.

## Where the data comes in

`models/staging/_sources.yml` is the seam between the two components: dlt
writes those tables, dbt only ever reads them. Nothing here writes to bronze,
and nothing in `ingestion/` reads what dbt produces.

Two things about that boundary are unfinished on purpose:

- **The source is named `bronze` but sits in `schema: oslo`.** Ingestion's
  `dataset_name` is still `oslo` from when every tier shared one schema. The
  tidy end state is bronze landing in a `bronze` schema so tier names and
  schema names agree; that is an ingestion change plus a table move, so it is
  deliberately not bundled in here.
- **The staging models are pass-through.** `stg_bysykkel__stations` computes
  `is_current` off the scd2 validity columns; the other three are `select *`.
  Column-level renames and casts want a loaded database to check against
  rather than a guess from an API doc, so they land after the first real run.

`stations` is the one source with history: bronze loads it scd2, so it is one
row per *version*, and staging deliberately does not filter to current.
Filtering there would throw away exactly what scd2 exists to keep. Consumers
that want today's list use `is_current`; a point-in-time join uses
`_dlt_valid_from` / `_dlt_valid_to`.

## Running it

```sh
uv run dbt parse             # config + refs, no database needed
uv run dbt build             # run models, then test them — into dev_*
uv run dbt build --target prod   # ... into oslo_*
uv run dbt source freshness  # how stale is bronze
```

`dbt build` rather than `dbt run` then `dbt test`: build interleaves them, so
a model whose test fails doesn't get built on top of.

Note the default target is `dev`, so the first of those is safe against a
production `POSTGRES_HOST`. It writes `dev_*` schemas nobody reads.

## Not wired up yet

No Dockerfile, no CI job, and no orchestration. `ingestion/` has all three, and
this component needs the same before it's more than a local tool:

- a path-filtered `transformation/**` job in `.github/workflows/test.yml`
  (`dbt parse` needs no database and would already catch a bad ref)
- an image in `build-push.yml`, and the `platform` repo tag bump
- a Dagster asset so gold rebuilds when bronze lands, rather than on a
  separate cron — the same argument that put ordering in the graph for
  landing → bronze
