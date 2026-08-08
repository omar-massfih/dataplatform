"""Runner for config-driven dlt pipelines.

Each pipeline is a YAML file under pipelines/ holding exactly one key,
`bronze`: the API loaded straight into the warehouse. Pass one or more config
paths explicitly:

    python run.py pipelines/weather.yaml
    python run.py pipelines/weather.yaml pipelines/other.yaml

Destination comes from DLT_DESTINATION, or the config's `destination` field;
credentials come from DESTINATION__POSTGRES__CREDENTIALS.

Configs are validated in config.py, once, before anything runs — so a layer
here is a plain dict whose keys are known to exist. Nothing here re-checks
them, and nothing here catches ConfigError: this module can't
produce a valid pipeline from a broken config, so that decision belongs to the
caller — `main()` turns it into an exit code, `orchestrator.py` logs it and
keeps its other jobs alive.
"""

from __future__ import annotations

import sys

import dlt

import config
from builders import SOURCE_BUILDERS


def run_pipeline(layer: config.Layer) -> None:
    pipeline = dlt.pipeline(
        pipeline_name=layer["pipeline_name"],
        destination=config.resolved_destination(layer),
        dataset_name=layer["dataset_name"],
    )
    resources = SOURCE_BUILDERS[layer["type"]](layer["source"])
    load_info = pipeline.run(
        resources, loader_file_format=layer.get("loader_file_format")
    )
    print(f"[{layer['pipeline_name']}] {load_info}")


def run_pipeline_file(path: str) -> None:
    for layer in config.load(path):
        run_pipeline(layer)


def main(argv: list[str]) -> None:
    """The boundary: the only layer that decides the process should stop."""
    paths = argv[1:]
    if not paths:
        sys.exit("usage: python run.py <pipeline.yaml> [more.yaml ...]")
    for path in paths:
        try:
            run_pipeline_file(path)
        except (config.ConfigError, OSError) as err:
            # a config we can't read or can't understand — report it as a
            # message rather than a traceback. Anything else is a real bug
            # or a load failure, and is more useful with its traceback intact.
            sys.exit(str(err))


if __name__ == "__main__":
    main(sys.argv)
