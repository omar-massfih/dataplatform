"""Runner for config-driven dlt pipelines.

Each source is a YAML file under sources/ with a `type` selecting a builder in
builders/ (currently only `rest_api`). Pass one or more config paths explicitly:

    python run.py sources/weather.yaml
    python run.py sources/weather.yaml sources/other.yaml

Destination comes from DLT_DESTINATION, or the config's `destination` field;
credentials come from DESTINATION__POSTGRES__CREDENTIALS.
"""

from __future__ import annotations

import os
import sys

import dlt
import yaml

from builders import BUILDERS


def run_config(path: str) -> None:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    source_type = cfg.get("type")
    if source_type is None:
        sys.exit(f"{path}: missing required 'type' field (have: {', '.join(BUILDERS)})")
    if source_type not in BUILDERS:
        sys.exit(
            f"{path}: unknown source type {source_type!r} (have: {', '.join(BUILDERS)})"
        )

    destination = os.getenv("DLT_DESTINATION", cfg.get("destination"))
    if destination is None:
        sys.exit(
            f"{path}: missing required 'destination' field (or set DLT_DESTINATION)"
        )

    pipeline = dlt.pipeline(
        pipeline_name=cfg["pipeline_name"],
        destination=destination,
        dataset_name=cfg["dataset_name"],
    )
    print(
        f"[{cfg['pipeline_name']}] {pipeline.run(BUILDERS[source_type](cfg['source']))}"
    )


def main(argv: list[str]) -> None:
    paths = argv[1:]
    if not paths:
        sys.exit("usage: python run.py <source.yaml> [more.yaml ...]")
    for path in paths:
        run_config(path)


if __name__ == "__main__":
    main(sys.argv)
