"""A dlt.transformer chained onto a resource, filtered by required fields,
doesn't care what produced that resource — so it lives here instead of
duplicated inside each builder.
"""

from __future__ import annotations

from functools import partial

import dlt


def _get_path(item: dict, path: str):
    value = item
    for key in path.split("."):
        if not isinstance(value, dict):
            value = None
            break
        value = value.get(key)
    if value is not None:
        return value
    return item.get(path.replace(".", "__"))


def _is_complete(item: dict, meta=None, *, require_fields: list[str]) -> bool:
    return all(_get_path(item, path) is not None for path in require_fields)


def _silver_for(name: str, bronze, silver_cfg: dict):
    transformer = dlt.transformer(
        lambda item: item,
        data_from=bronze,
        name=f"{name}_silver",
        table_name=silver_cfg.get("table_name", f"{name}_silver"),
        write_disposition=silver_cfg.get("write_disposition"),
        primary_key=silver_cfg.get("primary_key"),
    )
    # silver is bronze minus incomplete rows, so it has to normalize the same
    # way. Without this a bronze table that keeps a nested field as one JSON
    # column gets a silver twin that explodes it into child tables instead.
    transformer.max_table_nesting = bronze.max_table_nesting

    if require_fields := silver_cfg.get("require_fields"):
        transformer.add_filter(partial(_is_complete, require_fields=require_fields))
    return transformer


def attach(resources, silver_cfg: dict) -> list:
    if isinstance(resources, list):
        silver = [_silver_for(r.name, r, silver_cfg) for r in resources]
        return [*resources, *silver]

    return [resources, _silver_for(resources.name, resources, silver_cfg)]
