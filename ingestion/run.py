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
caller — `main()` turns it into an exit code, and Dagster fails the run
without taking the rest of the schedule down.
"""

from __future__ import annotations

import sys

import dlt

import config
from sources import SOURCE_TYPES

# Bronze appends, so the bucket accumulates a file per run; dating them lets a
# retention sweep drop whole days. In code rather than the environment because
# every silver `file_glob` is written to match it — split across the two and
# they drift silently, and the failure is silver matching nothing.
#
# `{table_name}` must lead: dlt allows only `{schema_name}` before it.
BRONZE_LAYOUT = "{table_name}/{YYYY}-{MM}-{DD}/{load_id}.{file_id}.{ext}"


def _destination(layer: config.Layer):
    name = config.resolved_destination(layer)
    if name == "filesystem":
        # bucket_url and credentials still resolve from the environment
        return dlt.destinations.filesystem(layout=BRONZE_LAYOUT)
    return name


def run_pipeline(layer: config.Layer) -> None:
    pipeline = dlt.pipeline(
        pipeline_name=layer["pipeline_name"],
        destination=_destination(layer),
        dataset_name=layer["dataset_name"],
    )
    resources = SOURCE_TYPES[layer["type"]].build(layer["source"])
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
            sys.exit(str(err))


if __name__ == "__main__":
    main(sys.argv)
