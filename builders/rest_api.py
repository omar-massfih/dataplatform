from __future__ import annotations

from functools import partial

import dlt
from dlt.sources.rest_api import rest_api_source


# meta is unused but required: dlt's add_map/add_filter may call the callback as (item, meta).
def _inject(item: dict, meta=None, *, fields: dict) -> dict:
    return {**fields, **item}


# API items are nested (e.g. data.instant.details.air_temperature); a plain .get()
# can't reach into them, and a missing/wrong-shaped step should mean "absent", not KeyError.
def _get_path(item: dict, path: str):
    value = item
    for key in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _is_complete(item: dict, meta=None, *, require_fields: list[str]) -> bool:
    return all(_get_path(item, path) is not None for path in require_fields)


def _build_bronze(source_cfg: dict):
    raw_resources = source_cfg.get("resources", [])
    # add_fields is a runner-only convention, not a rest_api_source key — strip it
    # before construction or dlt's resource validation rejects it.
    resources = [
        {k: v for k, v in res.items() if k != "add_fields"} for res in raw_resources
    ]

    # Same reason: silver is consumed separately in build(), not by rest_api_source.
    rest_api_cfg = {k: v for k, v in source_cfg.items() if k != "silver"}
    source = rest_api_source({**rest_api_cfg, "resources": resources})

    for res in raw_resources:
        if fields := res.get("add_fields"):
            source.resources[res["name"]].add_map(partial(_inject, fields=fields))

    return source


def _build_silver(source, resource_defaults: dict, silver_cfg: dict) -> list:
    # silver defaults to bronze's write_disposition/primary_key so it dedupes on the
    # same natural key by default; silver_cfg can still override either.
    hints = {**resource_defaults, **silver_cfg}
    require_fields = silver_cfg.get("require_fields", [])

    silver = []
    for name, bronze in source.resources.items():
        # data_from chains onto bronze's already-extracted items in this same pipeline
        # run — no second HTTP fetch, no reading back from the destination.
        transformer = dlt.transformer(
            lambda item: item,  # no reshaping needed, only filtering below
            data_from=bronze,
            name=f"{name}_silver",
            table_name=hints["table_name"],
            write_disposition=hints.get("write_disposition"),
            primary_key=hints.get("primary_key"),
        )
        if require_fields:
            transformer.add_filter(partial(_is_complete, require_fields=require_fields))
        silver.append(transformer)

    return silver


def build(source_cfg: dict):
    source = _build_bronze(source_cfg)

    silver_cfg = source_cfg.get("silver")
    if not silver_cfg:
        return source

    silver = _build_silver(source, source_cfg.get("resource_defaults", {}), silver_cfg)
    # Transformers built via data_from aren't auto-attached to their parent DltSource,
    # so they must ride alongside it — pipeline.run() accepts a source/resource/list of either.
    return [source, *silver]
