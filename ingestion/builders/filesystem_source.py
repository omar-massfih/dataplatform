from __future__ import annotations

from dlt.sources import incremental
from dlt.sources.filesystem import filesystem, read_parquet


def _build_resource(res: dict):
    resource = (
        filesystem(
            file_glob=res["file_glob"], incremental=incremental("modification_date")
        )
        | read_parquet()
    )
    resource = resource.with_name(res["name"])
    resource.apply_hints(
        table_name=res.get("table_name"),
        write_disposition=res.get("write_disposition"),
        primary_key=res.get("primary_key"),
        columns=res.get("columns"),
    )
    # bronze is where shape is decided, so it needs the nesting knob too
    if (nesting := res.get("max_table_nesting")) is not None:
        resource.max_table_nesting = nesting
    return resource


def build(source_cfg: dict):
    defaults = source_cfg.get("resource_defaults", {})
    return [_build_resource({**defaults, **res}) for res in source_cfg["resources"]]
