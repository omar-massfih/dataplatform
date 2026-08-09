"""Pipeline configs: read a YAML file, validate it, hand back runnable layers.

Everything a config could get wrong is caught here, once, before anything
executes — so `run.py` and `definitions.py` read a validated object rather
than guarding every access. Dagster loads the definitions at startup, so a
typo fails there instead of whenever the schedule happens to fire.

Everything is a `TypedDict` checked by dlt's own `validate_dict`, the same
validator the `rest_api` `source:` block goes through — one validation system
rather than two. It rejects unknown keys outright, so a file may declare
exactly `bronze`, and a layer only the fields below: a misspelt `enabld:` is
an error rather than a setting that silently does nothing.

A file declares both layers: `bronze` lands the API's response in object
storage as Parquet, `silver` reads it back into Postgres. `parse` returns them
in run order, and `run.py` runs them in that order so the files exist.

"Source" in this module always means dlt's: the `source:` block handed to a
builder. The file as a whole configures a *pipeline*, which is why they live
in `pipelines/`.
"""

from __future__ import annotations

import os
from typing import Any, TypedDict

import dlt
import yaml
from dlt.common.data_writers.writers import TLoaderFileFormat
from dlt.common.exceptions import DictValidationException
from dlt.common.validation import validate_dict

from sources import SOURCE_TYPES

# in run order: bronze writes Parquet to the bucket, silver reads it back
LAYERS = ("bronze", "silver")

# only bronze is a faithful copy of the source; silver is where the casting,
# deduplicating and filtering it forbids is supposed to happen
RAW_LAYERS = ("bronze",)


class ConfigError(Exception):
    """A pipeline config that can't be run. Raised where the problem is found,
    handled by whichever caller can decide what to do about it."""


class _LayerRequired(TypedDict):
    pipeline_name: str
    type: str
    dataset_name: str
    source: dict[str, Any]


class Layer(_LayerRequired, total=False):
    """One pipeline.

    Split in two because `TypedDict`'s `total` is per-class: the base holds
    what a layer must declare, this holds what it may.
    """

    destination: str
    loader_file_format: TLoaderFileFormat
    # schedule/enabled drive the Dagster schedule; run.py ignores both. There
    # is one schedule per *file*, on the first layer, and the later layers
    # follow as asset dependencies — so only the first layer may declare them,
    # which `parse` enforces rather than leaving a silver `schedule:` to look
    # like it does something.
    schedule: str
    enabled: bool


# Every silver `file_glob` is written to match this — split them and they
# drift, and the failure is silver matching nothing. `{table_name}` must lead:
# dlt allows only `{schema_name}` before it.
BRONZE_LAYOUT = "{table_name}/{YYYY}-{MM}-{DD}/{load_id}.{file_id}.{ext}"


def destination_for(layer: Layer):
    """The dlt destination to run this layer against.

    Here rather than in a caller because both `run.py` and `definitions.py`
    build pipelines, and a layout set in one but not the other would put
    bronze files where silver's glob cannot see them.
    """
    name = resolved_destination(layer)
    if name == "filesystem":
        return dlt.destinations.filesystem(layout=BRONZE_LAYOUT)
    return name


def resolved_destination(layer: Layer) -> str | None:
    """DLT_DESTINATION wins, so the test suite can substitute DuckDB. A
    function rather than a field: it reads the environment, which is not a
    property of the parsed document."""
    return os.getenv("DLT_DESTINATION") or layer.get("destination")


class PipelineFile(TypedDict):
    bronze: Layer
    silver: Layer


def _check(spec: Any, doc: Any, where: str) -> None:
    """Run dlt's validator and translate at the boundary: callers shouldn't
    have to know that this module happens to validate with dlt."""
    if not isinstance(doc, dict):
        # validate_dict assumes a mapping; anything else is AttributeError
        raise ConfigError(f"{where}: expected a mapping, got {type(doc).__name__}")
    try:
        validate_dict(spec, doc, path=where)
    except DictValidationException as err:
        raise ConfigError(str(err)) from err


def _check_raw(source: dict, where: str) -> None:
    """Reject hints that would stop a raw layer being raw.

    `write_disposition: merge` here is not malformed — dlt accepts it and the
    rows load — so nothing else would catch it.

    Knows `rest_api`'s block shape. With a second source type this belongs on
    `SourceType`, beside `spec` and `build`.
    """
    for block in [source.get("resource_defaults"), *source.get("resources", [])]:
        # resource_defaults may be absent, a `resources:` entry a bare string
        if not isinstance(block, dict):
            continue
        disposition = block.get("write_disposition")
        if disposition is not None and disposition != "append":
            raise ConfigError(
                f"{where}: write_disposition: {disposition!r} — a raw layer "
                "appends what the source returned; deduplicating is a job for "
                "whatever reads it"
            )
        if "primary_key" in block:
            raise ConfigError(
                f"{where}: primary_key — a raw layer has no key, because it "
                "keeps every row the source sent; the layer that deduplicates "
                "is where the key belongs"
            )


def parse(doc: Any, path: str = "<config>") -> list[Layer]:
    """Validate a whole pipeline doc, then return its layers in run order."""
    _check(PipelineFile, doc, path)

    layers = [doc[name] for name in LAYERS]
    for name, layer in zip(LAYERS, layers, strict=True):
        if name != LAYERS[0]:
            for key in ("schedule", "enabled"):
                if key in layer:
                    raise ConfigError(
                        f"{path}: {name}.{key} — only {LAYERS[0]} is scheduled; "
                        f"{name} runs as its dependency, so this would do nothing"
                    )
        source_type = SOURCE_TYPES.get(layer["type"])
        if source_type is None:
            raise ConfigError(
                f"{path}: {name}.type: unknown source type "
                f"(have: {', '.join(SOURCE_TYPES)})"
            )
        # destination can come from the environment, so it can't be a required key
        if not resolved_destination(layer):
            raise ConfigError(
                f"{path}: {name}.destination: missing (or set DLT_DESTINATION)"
            )
        _check(source_type.spec, layer["source"], f"{path}: {name}.source")
        # after _check, which is what establishes these are dicts
        if name in RAW_LAYERS:
            _check_raw(layer["source"], f"{path}: {name}.source")

    return layers


def load(path: str) -> list[Layer]:
    """Read and validate one pipeline file. Lets OSError through — a path that
    can't be opened is the caller's problem, not a malformed config."""
    with open(path, encoding="utf-8") as f:
        try:
            doc = yaml.safe_load(f)
        except yaml.YAMLError as err:
            raise ConfigError(f"{path}: not valid YAML: {err}") from err
    return parse(doc, path)
