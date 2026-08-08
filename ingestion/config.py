"""Source configs: read a YAML file, validate it, hand back runnable pipelines.

Everything a config could get wrong is caught here, once, before anything
executes — so `run.py` and `orchestrator.py` read a validated object rather
than guarding every access. Under the orchestrator that also means a typo
fails at startup instead of whenever the job happens to fire.

Everything is a `TypedDict` checked by dlt's own `validate_dict`, the same
validator the `rest_api` `source:` block goes through — one validation system
rather than two. It rejects unknown keys outright, so a source may declare
exactly `landing` and `bronze`, and a layer only the fields below: a misspelt
`enabld:` is an error rather than a setting that silently does nothing.
"""

from __future__ import annotations

import os
from typing import Any, TypedDict

import yaml
from dlt.common.data_writers.writers import TLoaderFileFormat
from dlt.common.exceptions import DictValidationException
from dlt.common.schema.typing import (
    TColumnNames,
    TTableSchemaColumns,
    TWriteDisposition,
)
from dlt.common.validation import validate_dict
from dlt.sources.rest_api.typing import RESTAPIConfig

from builders import BUILDERS

# in run order: landing writes files, bronze reads them back
LAYERS = ("landing", "bronze")


class ConfigError(Exception):
    """A source config that can't be run. Raised where the problem is found,
    handled by whichever caller can decide what to do about it."""


class _LayerRequired(TypedDict):
    pipeline_name: str
    type: str
    dataset_name: str
    source: dict[str, Any]


class Layer(_LayerRequired, total=False):
    """One pipeline: landing or bronze.

    Split in two because `TypedDict`'s `total` is per-class: the base holds
    what a layer must declare, this holds what it may.
    """

    destination: str
    # dlt's own literal, so `parqet` fails here rather than at load time
    loader_file_format: TLoaderFileFormat
    # orchestrator-only; run.py ignores both
    schedule: str
    enabled: bool


class _FilesystemResourceRequired(TypedDict):
    name: str
    file_glob: str


class FilesystemResource(_FilesystemResourceRequired, total=False):
    """`filesystem_source`'s own keys. Every name is dlt's — `file_glob` from
    `filesystem()`, the rest from `apply_hints()` — but the block is assembled
    by our builder, so dlt ships no TypedDict for the block as a whole.

    The *fields* are dlt's own types even so, which is what makes this worth
    more than `str`: `TWriteDisposition` rejects a typo'd `mrge`, and
    `TTableSchemaColumns` validates inside `columns`, down to `data_type`.
    """

    table_name: str
    write_disposition: TWriteDisposition
    primary_key: TColumnNames
    columns: TTableSchemaColumns
    max_table_nesting: int


class FilesystemSource(TypedDict):
    resources: list[FilesystemResource]


def resolved_destination(layer: Layer) -> str | None:
    """DLT_DESTINATION wins, so the test suite can substitute DuckDB. A
    function rather than a field: it reads the environment, which is not a
    property of the parsed document."""
    return os.getenv("DLT_DESTINATION") or layer.get("destination")


class Source(TypedDict):
    landing: Layer
    bronze: Layer


# each `source:` block belongs to whoever owns its shape: dlt's own
# `RESTAPIConfig`, or ours for the block our builder assembles
SOURCE_SPECS = {
    "rest_api": RESTAPIConfig,
    "filesystem_source": FilesystemSource,
}


def _check(spec: Any, doc: Any, where: str) -> None:
    """Run dlt's validator and translate at the boundary: callers shouldn't
    have to know that this module happens to validate with dlt."""
    if not isinstance(doc, dict):
        # validate_dict assumes a mapping and would raise AttributeError on
        # anything else — a config problem, so report it as one
        raise ConfigError(f"{where}: expected a mapping, got {type(doc).__name__}")
    try:
        validate_dict(spec, doc, path=where)
    except DictValidationException as err:
        raise ConfigError(str(err)) from err


def parse(doc: Any, path: str = "<config>") -> list[Layer]:
    """Validate a whole source doc, then return its layers in run order."""
    _check(Source, doc, path)

    layers = [doc[name] for name in LAYERS]
    for name, layer in zip(LAYERS, layers):
        # the registry is the source of truth for what `type` may be, so it's
        # checked here rather than as a Literal that would drift from BUILDERS
        if layer["type"] not in BUILDERS:
            raise ConfigError(
                f"{path}: {name}.type: unknown source type "
                f"(have: {', '.join(BUILDERS)})"
            )
        # destination can come from the environment, so it can't be a required key
        if not resolved_destination(layer):
            raise ConfigError(
                f"{path}: {name}.destination: missing (or set DLT_DESTINATION)"
            )
        # checked here rather than at build time, so a typo fails at startup
        # instead of whenever the job fires
        _check(SOURCE_SPECS[layer["type"]], layer["source"], f"{path}: {name}.source")

    return layers


def load(path: str) -> list[Layer]:
    """Read and validate one source file. Lets OSError through — a path that
    can't be opened is the caller's problem, not a malformed config."""
    with open(path, encoding="utf-8") as f:
        try:
            doc = yaml.safe_load(f)
        except yaml.YAMLError as err:
            raise ConfigError(f"{path}: not valid YAML: {err}") from err
    return parse(doc, path)
