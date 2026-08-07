"""Runner for config-driven dlt pipelines.

Each source is a YAML file under sources/ holding exactly three keys —
`landing`, `bronze` and `silver`. Pass one or more config paths explicitly:

    python run.py sources/weather.yaml
    python run.py sources/weather.yaml sources/other.yaml

Destination comes from DLT_DESTINATION, or the config's `destination` field;
credentials come from DESTINATION__POSTGRES__CREDENTIALS.

A bad config raises `ConfigError` where it's detected. Nothing in here catches
it: this module can't produce a valid pipeline from a broken config, so the
decision of what to do about that belongs to the caller — `main()` turns it
into an exit code, `orchestrator.py` logs it and keeps its other jobs alive.
"""

from __future__ import annotations

import os
import sys

import dlt
import yaml

from builders import BUILDERS
from transforms import silver


# in run order: landing writes files, bronze reads them back
LAYERS = ("landing", "bronze")
SILVER = "silver"
REQUIRED = [*LAYERS, SILVER]


class ConfigError(Exception):
    """A source config that can't be run. Raised where the problem is found,
    handled by whichever caller can decide what to do about it."""


def _kind(value) -> str:
    return "nothing" if value is None else type(value).__name__


def iter_pipelines(doc: dict, path: str = "<config>"):
    """Yield (cfg, silver_cfg) per pipeline layer, in run order.

    Every source declares the same three keys, so a reader never has to work
    out which shape a given file is. `silver` rides along with `bronze` — it's
    a cleaning pass over what bronze loaded, not a pipeline of its own.
    """
    if not isinstance(doc, dict):
        raise ConfigError(f"{path}: expected a mapping of {REQUIRED}, got {_kind(doc)}")
    if unknown := [key for key in doc if key not in REQUIRED]:
        raise ConfigError(
            f"{path}: unknown top-level key(s) {unknown} — "
            f"a source declares exactly {REQUIRED}"
        )
    if missing := [key for key in REQUIRED if key not in doc]:
        raise ConfigError(f"{path}: missing required key(s) {missing}")
    if empty := [key for key in REQUIRED if not isinstance(doc[key], dict)]:
        # a key present but with nothing under it reads as valid YAML, and
        # would otherwise fail much later as an AttributeError on None
        raise ConfigError(f"{path}: key(s) {empty} must each be a block, not empty")

    for layer in LAYERS:
        yield doc[layer], doc[SILVER] if layer == "bronze" else None


def run_pipeline(cfg: dict, path: str, silver_cfg: dict | None = None) -> None:
    source_type = cfg.get("type")
    if source_type is None:
        raise ConfigError(
            f"{path}: missing required 'type' field (have: {', '.join(BUILDERS)})"
        )
    if source_type not in BUILDERS:
        raise ConfigError(
            f"{path}: unknown source type {source_type!r} (have: {', '.join(BUILDERS)})"
        )

    destination = os.getenv("DLT_DESTINATION", cfg.get("destination"))
    if destination is None:
        raise ConfigError(
            f"{path}: missing required 'destination' field (or set DLT_DESTINATION)"
        )

    pipeline = dlt.pipeline(
        pipeline_name=cfg["pipeline_name"],
        destination=destination,
        dataset_name=cfg["dataset_name"],
    )
    resources = BUILDERS[source_type](cfg["source"])
    if silver_cfg:
        resources = silver.attach(resources, silver_cfg)

    load_info = pipeline.run(
        resources, loader_file_format=cfg.get("loader_file_format")
    )
    print(f"[{cfg['pipeline_name']}] {load_info}")


def run_config(path: str) -> None:
    with open(path, encoding="utf-8") as f:
        doc = yaml.safe_load(f)

    for cfg, silver_cfg in iter_pipelines(doc, path):
        run_pipeline(cfg, path, silver_cfg)


def main(argv: list[str]) -> None:
    """The boundary: the only layer that decides the process should stop."""
    paths = argv[1:]
    if not paths:
        sys.exit("usage: python run.py <source.yaml> [more.yaml ...]")
    for path in paths:
        try:
            run_config(path)
        except (ConfigError, OSError, yaml.YAMLError) as err:
            # a config we can't read or can't understand — report it as a
            # message rather than a traceback. Anything else is a real bug
            # or a load failure, and is more useful with its traceback intact.
            sys.exit(str(err))


if __name__ == "__main__":
    main(sys.argv)
