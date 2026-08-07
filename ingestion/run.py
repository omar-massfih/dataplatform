"""Runner for config-driven dlt pipelines.

Each source is a YAML file under sources/ holding exactly three keys —
`landing`, `bronze` and `silver`. Pass one or more config paths explicitly:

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
from transforms import silver


# in run order: landing writes files, bronze reads them back
LAYERS = ("landing", "bronze")
SILVER = "silver"


def iter_pipelines(doc: dict, path: str = "<config>"):
    """Yield (cfg, silver_cfg) per pipeline layer, in run order.

    Every source declares the same three keys, so a reader never has to work
    out which shape a given file is. `silver` rides along with `bronze` — it's
    a cleaning pass over what bronze loaded, not a pipeline of its own.
    """
    if unknown := [key for key in doc if key not in (*LAYERS, SILVER)]:
        sys.exit(
            f"{path}: unknown top-level key(s) {unknown} — "
            f"a source declares exactly {[*LAYERS, SILVER]}"
        )
    if missing := [key for key in (*LAYERS, SILVER) if key not in doc]:
        sys.exit(f"{path}: missing required key(s) {missing}")

    for layer in LAYERS:
        yield doc[layer], doc[SILVER] if layer == "bronze" else None


def run_pipeline(cfg: dict, path: str, silver_cfg: dict | None = None) -> None:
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
    paths = argv[1:]
    if not paths:
        sys.exit("usage: python run.py <source.yaml> [more.yaml ...]")
    for path in paths:
        run_config(path)


if __name__ == "__main__":
    main(sys.argv)
