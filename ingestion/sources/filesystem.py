"""Reading Parquet back out of the bucket — what silver is built on.

dlt ships `filesystem()` and `read_parquet()` but no source function pairing
them, and no TypedDict for the config block, so both are assembled here.
"""

from __future__ import annotations

from typing import TypedDict

import dlt
from dlt.common.schema.typing import (
    TColumnNames,
    TTableSchemaColumns,
    TWriteDisposition,
)
from dlt.sources import incremental
from dlt.sources.filesystem import filesystem, read_parquet


class _ResourceRequired(TypedDict):
    name: str
    file_glob: str


class Resource(_ResourceRequired, total=False):
    """Every name is dlt's — `file_glob` from `filesystem()`, the rest from
    `apply_hints()` — but the block is assembled here, so dlt ships no
    TypedDict for it as a whole.

    The *fields* are dlt's own types even so: `TWriteDisposition` rejects a
    typo'd `mrge`, and `TTableSchemaColumns` validates inside `columns`, down
    to `data_type`.
    """

    table_name: str
    write_disposition: TWriteDisposition
    primary_key: TColumnNames
    columns: TTableSchemaColumns
    max_table_nesting: int


class Spec(TypedDict):
    resources: list[Resource]


def _resource(res: dict):
    resource = (
        filesystem(
            file_glob=res["file_glob"], incremental=incremental("modification_date")
        )
        | read_parquet()
    )
    # with_name returns a clone; it also renames the parent pipe, which is what
    # gives each resource its own incremental cursor instead of a shared one
    resource = resource.with_name(res["name"])
    resource.apply_hints(
        table_name=res.get("table_name"),
        write_disposition=res.get("write_disposition"),
        primary_key=res.get("primary_key"),
        columns=res.get("columns"),
    )
    # `is not None`, not truthiness: 0 is a meaningful value here
    if (nesting := res.get("max_table_nesting")) is not None:
        resource.max_table_nesting = nesting
    return resource


def build(source: dict) -> dlt.sources.DltSource:
    # the source name becomes part of every asset key dagster-dlt derives, so
    # it is fixed here rather than left incidental
    @dlt.source(name="filesystem_source")
    def _source():
        return [_resource(res) for res in source["resources"]]

    return _source()
