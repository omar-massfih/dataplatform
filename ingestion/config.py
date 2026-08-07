"""Source configs: read a YAML file, validate it, hand back runnable pipelines.

Everything a config could get wrong is caught here, once, before anything
executes — so `run.py` and `orchestrator.py` read a validated object rather
than guarding every access. Under the orchestrator that also means a typo
fails at startup instead of whenever the job happens to fire.

`extra="forbid"` on both models does a lot of the work: a source may declare
exactly `landing`/`bronze`/`silver`, and a layer only the fields below, so a
misspelt `enabld:` is an error rather than a setting that silently does
nothing.
"""

from __future__ import annotations

import os
from typing import Any, NamedTuple

import yaml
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


class Silver(BaseModel):
    """Not a pipeline — a cleaning pass over whatever bronze loaded."""

    model_config = ConfigDict(extra="forbid")

    write_disposition: str | None = None
    primary_key: list[str] | None = None
    require_fields: list[str] | None = None
    table_name: str | None = None


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    landing: Layer
    bronze: Layer
    silver: Silver


class Pipeline(NamedTuple):
    layer: Layer
    silver: dict | None


def _format(err: ValidationError) -> str:
    def one(error: dict) -> str:
        where = ".".join(str(part) for part in error["loc"]) or "<root>"
        # pydantic prefixes messages raised by our own validators
        return f"{where}: {error['msg'].removeprefix('Value error, ')}"

    return "; ".join(one(error) for error in err.errors())


def parse(doc: Any, path: str = "<config>") -> list[Pipeline]:
    """Validate a whole source doc, then return its pipelines in run order."""
    try:
        source = Source.model_validate(doc)
    except ValidationError as err:
        # translate at a real boundary: callers shouldn't have to know that
        # this module happens to validate with pydantic
        raise ConfigError(f"{path}: {_format(err)}") from err

    # destination can come from the environment, so it can't be a field default
    for name in LAYERS:
        if not getattr(source, name).resolved_destination:
            raise ConfigError(
                f"{path}: {name}.destination: missing (or set DLT_DESTINATION)"
            )

    silver = source.silver.model_dump(exclude_none=True)
    return [
        Pipeline(source.landing, None),
        Pipeline(source.bronze, silver or None),
    ]


def load(path: str) -> list[Pipeline]:
    """Read and validate one source file. Lets OSError through — a path that
    can't be opened is the caller's problem, not a malformed config."""
    with open(path, encoding="utf-8") as f:
        try:
            doc = yaml.safe_load(f)
        except yaml.YAMLError as err:
            raise ConfigError(f"{path}: not valid YAML: {err}") from err
    return parse(doc, path)
