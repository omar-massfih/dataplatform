"""Runner for config-driven dlt pipelines.

Each source is a YAML file under sources/ with a `type` selecting a builder in
builders/ (currently only `rest_api`). Run one config, or every sources/*.yaml:

    python run.py sources/weather.yaml
    python run.py                    # all sources/*.yaml

Destination comes from DLT_DESTINATION, or the config's `destination` field;
credentials come from DESTINATION__POSTGRES__CREDENTIALS.
"""
from __future__ import annotations

import glob
import os
import sys

import dlt
import yaml

from builders import BUILDERS

SOURCES_DIR = os.path.join(os.path.dirname(__file__), "sources")


def run_config(path: str) -> None:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    source_type = cfg.get("type")
    if source_type is None:
        sys.exit(f"{path}: missing required 'type' field (have: {', '.join(BUILDERS)})")
    if source_type not in BUILDERS:
        sys.exit(f"{path}: unknown source type {source_type!r} (have: {', '.join(BUILDERS)})")

    destination = os.getenv("DLT_DESTINATION", cfg.get("destination"))
    if destination is None:
        sys.exit(f"{path}: missing required 'destination' field (or set DLT_DESTINATION)")

    pipeline = dlt.pipeline(
        pipeline_name=cfg["pipeline_name"],
        destination=destination,
        dataset_name=cfg["dataset_name"],
    )
    print(f"[{cfg['pipeline_name']}] {pipeline.run(BUILDERS[source_type](cfg['source']))}")


def main(argv: list[str]) -> None:
    paths = argv[1:] or sorted(glob.glob(os.path.join(SOURCES_DIR, "*.yaml")))
    if not paths:
        sys.exit("no source configs found under sources/")
    for path in paths:
        run_config(path)


if __name__ == "__main__":
    main(sys.argv)
