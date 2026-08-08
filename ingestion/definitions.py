"""Dagster definitions, built from pipelines/*.yaml.

The YAML stays the source of truth. Each layer becomes an asset and silver
declares bronze as a dependency, so ordering is an edge in the graph rather
than a gap between two cron times — under the previous scheduler, a bronze
that failed or overran still let silver fire, and silver would read a stale
bucket and report success.

One job per pipeline file, scheduled on the bronze layer's cron. Silver needs
no schedule of its own: it runs when bronze finishes, or not at all.

Assets call `run_pipeline` rather than dlt directly, so the runner stays the
single execution path and `python run.py <file>` keeps working unchanged.
"""

from __future__ import annotations

import glob
import os
from pathlib import Path

import dagster as dg

import config
from run import run_pipeline

PIPELINES_DIR = os.path.join(os.path.dirname(__file__), "pipelines")


def _asset_for(layer: config.Layer, tier: str, source: str, deps: list[dg.AssetKey]):
    @dg.asset(
        name=source,
        key_prefix=tier,
        deps=deps,
        group_name=source,
        description=f"{tier}: {layer['pipeline_name']} -> {layer.get('destination')}",
        op_tags={"tier": tier},
    )
    # no `context` parameter: `from __future__ import annotations` makes its
    # type hint a string that dagster cannot resolve, and it is unused anyway
    def _run() -> dg.MaterializeResult:
        # `layer` is this factory call's, so each asset keeps its own
        run_pipeline(layer)
        return dg.MaterializeResult(
            metadata={
                "pipeline": layer["pipeline_name"],
                "destination": str(config.resolved_destination(layer)),
                "type": layer["type"],
            }
        )

    return _run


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
            assets.append(_asset_for(layer, tier, source, previous))
            key = dg.AssetKey([tier, source])
            keys.append(key)
            previous = [key]

        job = dg.define_asset_job(
            name=f"{source}_job", selection=dg.AssetSelection.assets(*keys)
        )
        jobs.append(job)

        # the file's cadence is the first layer's; the rest follow by dependency
        head = layers[0]
        if schedule := head.get("schedule"):
            schedules.append(
                dg.ScheduleDefinition(
                    name=f"{source}_schedule",
                    job=job,
                    cron_schedule=schedule,
                    # `enabled: false` ships the schedule but leaves it off, so
                    # a pipeline is visible in the UI before it is live
                    default_status=(
                        dg.DefaultScheduleStatus.RUNNING
                        if head.get("enabled", False)
                        else dg.DefaultScheduleStatus.STOPPED
                    ),
                )
            )

    return dg.Definitions(assets=assets, jobs=jobs, schedules=schedules)


defs = build_defs()
