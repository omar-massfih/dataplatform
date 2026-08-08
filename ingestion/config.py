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
from dlt.sources.rest_api.typing import RESTAPIConfig

from builders import SOURCE_BUILDERS

# one layer, so one pipeline: the API straight into the warehouse
LAYERS = ("bronze",)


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


# the `source:` block is dlt's own, so dlt's TypedDict is what checks it
SOURCE_SPECS = {
    "rest_api": RESTAPIConfig,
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
    """Validate a whole pipeline doc, then return its layers in run order."""
    _check(PipelineFile, doc, path)

    layers = [doc[name] for name in LAYERS]
    for name, layer in zip(LAYERS, layers):
        # the registry is the source of truth for what `type` may be, so it's
        # checked here rather than as a Literal that would drift from it
        if layer["type"] not in SOURCE_BUILDERS:
            raise ConfigError(
                f"{path}: {name}.type: unknown source type "
                f"(have: {', '.join(SOURCE_BUILDERS)})"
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
    """Read and validate one pipeline file. Lets OSError through — a path that
    can't be opened is the caller's problem, not a malformed config."""
    with open(path, encoding="utf-8") as f:
        try:
            doc = yaml.safe_load(f)
        except yaml.YAMLError as err:
            raise ConfigError(f"{path}: not valid YAML: {err}") from err
    return parse(doc, path)
