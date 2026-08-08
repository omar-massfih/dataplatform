"""Pipeline configs: read a YAML file, validate it, hand back runnable layers.

Everything a config could get wrong is caught here, once, before anything
executes — so `run.py` and `orchestrator.py` read a validated object rather
than guarding every access. Under the orchestrator that also means a typo
fails at startup instead of whenever the job happens to fire.

Everything is a `TypedDict` checked by dlt's own `validate_dict`, the same
validator the `rest_api` `source:` block goes through — one validation system
rather than two. It rejects unknown keys outright, so a file may declare
exactly `bronze`, and a layer only the fields below: a misspelt `enabld:` is
an error rather than a setting that silently does nothing.

`LAYERS` is still a tuple, and `parse` still returns a list, because a file
having exactly one layer is a current fact rather than a structural one — a
landing layer writing to a bucket was here before and may be again.

"Source" in this module always means dlt's: the `source:` block handed to a
builder. The file as a whole configures a *pipeline*, which is why they live
in `pipelines/`.
"""

from __future__ import annotations

import os
from typing import Any, TypedDict

import yaml
from dlt.common.data_writers.writers import TLoaderFileFormat
from dlt.common.exceptions import DictValidationException
from dlt.common.validation import validate_dict

from sources import SOURCE_TYPES

LAYERS = ("bronze",)

# Layers that must stay a faithful copy of what the source returned. Named
# rather than assumed to be all of them: `LAYERS` is a tuple on purpose, and a
# silver layer would want exactly the hints this rejects.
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
    # dlt's own literal, so `parqet` fails here rather than at load time
    loader_file_format: TLoaderFileFormat
    # orchestrator-only; run.py ignores both
    schedule: str
    enabled: bool


def resolved_destination(layer: Layer) -> str | None:
    """DLT_DESTINATION wins, so the test suite can substitute DuckDB. A
    function rather than a field: it reads the environment, which is not a
    property of the parsed document."""
    return os.getenv("DLT_DESTINATION") or layer.get("destination")


class PipelineFile(TypedDict):
    bronze: Layer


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


def _check_raw(source: dict, where: str) -> None:
    """Reject hints that would stop a raw layer being raw.

    Unlike a typo, `write_disposition: merge` here is not malformed — dlt
    accepts it, the pipeline runs, the rows load. It just quietly stops being
    bronze, and nothing else would catch that. Rejecting beats silently
    overriding: a config that says `merge` while the runner appends is worse
    than one that fails to start.

    Knows `rest_api`'s block shape. With a second source type this belongs on
    `SourceType`, beside `spec` and `build`.
    """
    for block in [source.get("resource_defaults"), *source.get("resources", [])]:
        # resource_defaults is optional, and a `resources:` entry may be a
        # bare string naming an endpoint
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
        # the registry is the source of truth for what `type` may be, so it's
        # checked here rather than as a Literal that would drift from it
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
        # checked here rather than at build time, so a typo fails at startup
        # instead of whenever the job fires
        _check(source_type.spec, layer["source"], f"{path}: {name}.source")
        # shape first, then policy: _check_raw can index into a block only
        # because dlt's spec has already established it is one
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
