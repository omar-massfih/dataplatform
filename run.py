"""Runner for config-driven dlt pipelines.

Each source is a YAML file under sources/ with a `type` selecting a builder in
builders/ (currently only `rest_api`, `filesystem_source`). A file is either a
single pipeline config at the top level, or a `pipelines:` list of several
(e.g. a landing stage feeding a raw stage — different destinations, so they
can't share one dlt.pipeline() run). Pass one or more config paths explicitly:

    python run.py sources/weather.yaml
    python run.py sources/weather.yaml sources/other.yaml

Every pipeline in a file runs, in order, on each invocation.

Destination comes from DLT_DESTINATION, or the config's `destination` field;
credentials come from DESTINATION__POSTGRES__CREDENTIALS.
"""

from __future__ import annotations

import os
import sys

import dlt
import yaml

from builders import BUILDERS


def run_pipeline(cfg: dict, path: str) -> None:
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
    load_info = pipeline.run(
        BUILDERS[source_type](cfg["source"]),
        loader_file_format=cfg.get("loader_file_format"),
    )
    print(f"[{cfg['pipeline_name']}] {load_info}")


def run_config(path: str) -> None:
    with open(path, encoding="utf-8") as f:
        doc = yaml.safe_load(f)

    for cfg in doc.get("pipelines", [doc]):
        run_pipeline(cfg, path)


def main(argv: list[str]) -> None:
    paths = argv[1:]
    if not paths:
        sys.exit("usage: python run.py <source.yaml> [more.yaml ...]")
    for path in paths:
        run_config(path)


if __name__ == "__main__":
    main(sys.argv)
