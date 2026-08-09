"""Dagster definitions, built from pipelines/*.yaml.

The YAML stays the source of truth. Each dlt *resource* becomes an asset via
`dagster_dlt.dlt_assets`, so Dagster executes dlt itself and surfaces its load
metadata rather than treating a whole layer as one opaque call.

Ordering is an edge in the graph, not a gap between two cron times. Under the
previous scheduler each layer had its own cron 30 minutes apart; a landing that
failed or overran still let bronze fire, and bronze would read a stale bucket,
load nothing and report success.

Asset keys are `<tier>/<source>/<resource>`, e.g. `landing/weather/oslo_hourly`.
Every bronze asset for a source depends on every landing asset for it, because
bronze reads one glob covering whatever landing wrote — `holidays` landing is
three per-year resources feeding one bronze table.

One job and one schedule per pipeline *file*, on the landing layer's cron;
bronze needs none of its own.
"""

import glob
import os
from pathlib import Path

import dagster as dg
import dlt
from dagster_dlt import DagsterDltResource, DagsterDltTranslator, dlt_assets
from dagster_dlt.translator import DltResourceTranslatorData

import config
from sources import SOURCE_TYPES

PIPELINES_DIR = os.path.join(os.path.dirname(__file__), "pipelines")


class _LayerTranslator(DagsterDltTranslator):
    """Names assets per layer and wires bronze's dependency on landing.

    dagster-dlt's default key is `dlt_<source>_<resource>`, and its default
    dependency walks a transformer back to its parent pipe — which for the
    filesystem source points at `filesystem_<name>`, an asset nothing declares.
    Both are replaced.
    """

    def __init__(self, tier: str, source: str, deps: list[dg.AssetKey]):
        self._tier = tier
        self._source = source
        self._deps = deps

    def get_asset_spec(self, data: DltResourceTranslatorData) -> dg.AssetSpec:
        spec = super().get_asset_spec(data)
        return spec.replace_attributes(
            key=dg.AssetKey([self._tier, self._source, data.resource.name]),
            deps=self._deps,
            group_name=self._source,
            description=f"{self._tier}: {self._source}/{data.resource.name}",
        )


def _layer_assets(dlt_source, layer: config.Layer, tier: str, source: str, deps: list):
    pipeline = dlt.pipeline(
        pipeline_name=layer["pipeline_name"],
        destination=config.destination_for(layer),
        dataset_name=layer["dataset_name"],
    )

    @dlt_assets(
        dlt_source=dlt_source,
        dlt_pipeline=pipeline,
        name=f"{tier}_{source}",
        dagster_dlt_translator=_LayerTranslator(tier, source, deps),
    )
    def _assets(context: dg.AssetExecutionContext, dlt: DagsterDltResource):
        yield from dlt.run(
            context=context, loader_file_format=layer.get("loader_file_format")
        )

    return _assets


def build_defs(pipelines_dir: str = PIPELINES_DIR) -> dg.Definitions:
    assets: list = []
    jobs: list = []
    schedules: list = []

    for path in sorted(glob.glob(os.path.join(pipelines_dir, "*.yaml"))):
        source = Path(path).stem
        layers = config.load(path)

        keys: list[dg.AssetKey] = []
        previous: list[dg.AssetKey] = []
        for tier, layer in zip(config.LAYERS, layers, strict=True):
            dlt_source = SOURCE_TYPES[layer["type"]].build(layer["source"])
            assets.append(_layer_assets(dlt_source, layer, tier, source, previous))
            tier_keys = [
                dg.AssetKey([tier, source, name]) for name in dlt_source.resources
            ]
            keys.extend(tier_keys)
            previous = tier_keys

        jobs.append(
            dg.define_asset_job(
                name=f"{source}_job", selection=dg.AssetSelection.assets(*keys)
            )
        )

        head = layers[0]
        if schedule := head.get("schedule"):
            schedules.append(
                dg.ScheduleDefinition(
                    name=f"{source}_schedule",
                    job=jobs[-1],
                    cron_schedule=schedule,
                    # `enabled: false` ships the schedule but leaves it off
                    default_status=(
                        dg.DefaultScheduleStatus.RUNNING
                        if head.get("enabled", False)
                        else dg.DefaultScheduleStatus.STOPPED
                    ),
                )
            )

    return dg.Definitions(
        assets=assets,
        jobs=jobs,
        schedules=schedules,
        resources={"dlt": DagsterDltResource()},
    )


defs = build_defs()
