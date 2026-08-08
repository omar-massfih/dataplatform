"""What a pipeline's `type:` selects.

One registry, not two: a type's spec and its builder are the same fact, and
splitting them let them disagree — a type present in one and missing from the
other raised a bare `KeyError` out of `config.parse` instead of a
`ConfigError`. Pairing them makes that unrepresentable.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple, TypedDict

from dlt.common.schema.typing import (
    TColumnNames,
    TTableSchemaColumns,
    TWriteDisposition,
)
from dlt.sources import incremental
from dlt.sources.filesystem import filesystem, read_parquet
from dlt.sources.rest_api import rest_api_resources
from dlt.sources.rest_api.typing import RESTAPIConfig


class SourceType(NamedTuple):
    """`spec` validates the `source:` block, `build` turns it into resources."""

    spec: Any
    build: Callable[[dict], Any]


class _FilesystemResourceRequired(TypedDict):
    name: str
    file_glob: str


class FilesystemResource(_FilesystemResourceRequired, total=False):
    """`filesystem_source`'s own keys. Every name is dlt's — `file_glob` from
    `filesystem()`, the rest from `apply_hints()` — but the block is assembled
    here, so dlt ships no TypedDict for it as a whole.

    The *fields* are dlt's own types even so: `TWriteDisposition` rejects a
    typo'd `mrge`, and `TTableSchemaColumns` validates inside `columns`, down
    to `data_type`.
    """

    table_name: str
    write_disposition: TWriteDisposition
    primary_key: TColumnNames
    columns: TTableSchemaColumns
    max_table_nesting: int


class FilesystemSource(TypedDict):
    resources: list[FilesystemResource]


def _filesystem_resource(res: dict):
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


def _filesystem_source(source: dict):
    return [_filesystem_resource(res) for res in source["resources"]]


SOURCE_TYPES = {
    "rest_api": SourceType(spec=RESTAPIConfig, build=rest_api_resources),
    "filesystem_source": SourceType(spec=FilesystemSource, build=_filesystem_source),
}
