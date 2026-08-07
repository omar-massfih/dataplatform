"""Source configs: read a YAML file, validate it, hand back runnable pipelines.

Everything a config could get wrong is caught here, once, before anything
executes — so `run.py` and `orchestrator.py` read a validated object rather
than guarding every access. Under the orchestrator that also means a typo
fails at startup instead of whenever the job happens to fire.

`extra="forbid"` on both models does a lot of the work: a source may declare
exactly `landing` and `bronze`, and a layer only the fields below, so a
misspelt `enabld:` is an error rather than a setting that silently does
nothing.
"""

from __future__ import annotations

import os
from typing import Any

import yaml
from dlt.common.exceptions import DictValidationException
from dlt.common.validation import validate_dict
from dlt.sources.rest_api.typing import RESTAPIConfig
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from builders import BUILDERS

# in run order: landing writes files, bronze reads them back
LAYERS = ("landing", "bronze")


class ConfigError(Exception):
    """A source config that can't be run. Raised where the problem is found,
    handled by whichever caller can decide what to do about it."""


class Layer(BaseModel):
    """One pipeline: landing or bronze."""

    model_config = ConfigDict(extra="forbid")

    pipeline_name: str
    type: str
    dataset_name: str
    source: dict[str, Any]
    destination: str | None = None
    loader_file_format: str | None = None
    # orchestrator-only; run.py ignores both
    schedule: str | None = None
    enabled: bool = False

    @field_validator("type")
    @classmethod
    def _known_builder(cls, value: str) -> str:
        if value not in BUILDERS:
            raise ValueError(f"unknown source type (have: {', '.join(BUILDERS)})")
        return value

    @property
    def resolved_destination(self) -> str | None:
        """DLT_DESTINATION wins, so the test suite can substitute DuckDB."""
        return os.getenv("DLT_DESTINATION") or self.destination


class FilesystemResource(BaseModel):
    """`filesystem_source`'s own keys. Every name is dlt's — `file_glob` from
    `filesystem()`, the rest from `apply_hints()` — but the block is assembled
    by our builder, so there's no dlt TypedDict to check it against."""

    model_config = ConfigDict(extra="forbid")

    name: str
    file_glob: str
    table_name: str | None = None
    write_disposition: str | None = None
    primary_key: list[str] | None = None
    columns: dict[str, Any] | None = None
    max_table_nesting: int | None = None


class FilesystemSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resources: list[FilesystemResource]


def _validate_rest_api(source: dict, where: str) -> None:
    # dlt's own validator, not pydantic: RESTAPIConfig is a TypedDict, and
    # pydantic lets unknown keys through it — a typo'd `pathh` or `table_nam`
    # validates clean. dlt checks its own shapes properly.
    try:
        validate_dict(RESTAPIConfig, source, path=where)
    except DictValidationException as err:
        raise ConfigError(str(err)) from err


def _validate_filesystem_source(source: dict, where: str) -> None:
    try:
        FilesystemSource.model_validate(source)
    except ValidationError as err:
        raise ConfigError(f"{where}: {_format(err)}") from err


SOURCE_VALIDATORS = {
    "rest_api": _validate_rest_api,
    "filesystem_source": _validate_filesystem_source,
}


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    landing: Layer
    bronze: Layer


def _format(err: ValidationError) -> str:
    def one(error: dict) -> str:
        where = ".".join(str(part) for part in error["loc"]) or "<root>"
        # pydantic prefixes messages raised by our own validators
        return f"{where}: {error['msg'].removeprefix('Value error, ')}"

    return "; ".join(one(error) for error in err.errors())


def parse(doc: Any, path: str = "<config>") -> list[Layer]:
    """Validate a whole source doc, then return its layers in run order."""
    try:
        source = Source.model_validate(doc)
    except ValidationError as err:
        # translate at a real boundary: callers shouldn't have to know that
        # this module happens to validate with pydantic
        raise ConfigError(f"{path}: {_format(err)}") from err

    for name in LAYERS:
        layer = getattr(source, name)
        # destination can come from the environment, so it can't be a field default
        if not layer.resolved_destination:
            raise ConfigError(
                f"{path}: {name}.destination: missing (or set DLT_DESTINATION)"
            )
        # the `source:` block belongs to the builder, so it's checked by
        # whatever owns its shape — here rather than at build time, so a typo
        # fails at startup instead of whenever the job fires
        SOURCE_VALIDATORS[layer.type](layer.source, f"{path}: {name}.source")

    return [getattr(source, name) for name in LAYERS]


def load(path: str) -> list[Layer]:
    """Read and validate one source file. Lets OSError through — a path that
    can't be opened is the caller's problem, not a malformed config."""
    with open(path, encoding="utf-8") as f:
        try:
            doc = yaml.safe_load(f)
        except yaml.YAMLError as err:
            raise ConfigError(f"{path}: not valid YAML: {err}") from err
    return parse(doc, path)
