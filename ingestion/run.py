"""Runner for config-driven dlt pipelines.

Each source is a YAML file under sources/ holding exactly three keys —
`landing`, `bronze` and `silver`. Pass one or more config paths explicitly:

    python run.py sources/weather.yaml
    python run.py sources/weather.yaml sources/other.yaml

Destination comes from DLT_DESTINATION, or the config's `destination` field;
credentials come from DESTINATION__POSTGRES__CREDENTIALS.

Configs are validated in config.py, once, before anything runs. Nothing here
re-checks them, and nothing here catches ConfigError: this module can't
produce a valid pipeline from a broken config, so that decision belongs to the
caller — `main()` turns it into an exit code, `orchestrator.py` logs it and
keeps its other jobs alive.
"""

from __future__ import annotations

import sys

import dlt

import config
from builders import BUILDERS
from transforms import silver


def run_pipeline(layer: config.Layer, silver_cfg: dict | None = None) -> None:
    pipeline = dlt.pipeline(
        pipeline_name=layer.pipeline_name,
        destination=layer.resolved_destination,
        dataset_name=layer.dataset_name,
    )
    resources = BUILDERS[layer.type](layer.source)
    if silver_cfg:
        resources = silver.attach(resources, silver_cfg)

    load_info = pipeline.run(resources, loader_file_format=layer.loader_file_format)
    print(f"[{layer.pipeline_name}] {load_info}")


def run_config(path: str) -> None:
    for layer, silver_cfg in config.load(path):
        run_pipeline(layer, silver_cfg)


def main(argv: list[str]) -> None:
    """The boundary: the only layer that decides the process should stop."""
    paths = argv[1:]
    if not paths:
        sys.exit("usage: python run.py <source.yaml> [more.yaml ...]")
    for path in paths:
        try:
            run_config(path)
        except (config.ConfigError, OSError) as err:
            # a config we can't read or can't understand — report it as a
            # message rather than a traceback. Anything else is a real bug
            # or a load failure, and is more useful with its traceback intact.
            sys.exit(str(err))


if __name__ == "__main__":
    main(sys.argv)
