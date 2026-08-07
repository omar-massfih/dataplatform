"""Cron-based orchestrator for sources/*.yaml.

Runs forever in a single process, firing each pipeline on its own `schedule`:

    python orchestrator.py

Each layer of a source becomes its own job, not one job per file, since
landing and bronze need different cadences. Every pipeline must declare
`schedule` and `enabled: true` — sources are opt-in. One pipeline failing
doesn't stop the others.
"""

from __future__ import annotations

import glob
import logging
import os

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

import config
from run import run_pipeline

SOURCES_DIR = os.path.join(os.path.dirname(__file__), "sources")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("orchestrator")


def _run_job(layer: config.Layer, path: str, silver_cfg: dict | None) -> None:
    """A scheduled job is its own boundary, which is what earns the broad
    catch: one pipeline failing has a valid alternative — log it and let the
    others keep their schedule — where letting it escape would kill them all.
    The next tick retries, so nothing is lost by not exiting.
    """
    try:
        run_pipeline(layer, silver_cfg)
    except Exception:
        logger.exception("%s: pipeline failed", path)


def main() -> None:
    scheduler = BlockingScheduler()

    for path in sorted(glob.glob(os.path.join(SOURCES_DIR, "*.yaml"))):
        for layer, silver_cfg in config.load(path):
            if not layer.enabled:
                logger.info("skipping %s (%s): disabled", layer.pipeline_name, path)
                continue

            if not layer.schedule:
                raise config.ConfigError(
                    f"{path}: {layer.pipeline_name}: missing required 'schedule' field"
                )

            scheduler.add_job(
                _run_job,
                trigger=CronTrigger.from_crontab(layer.schedule),
                args=[layer, path, silver_cfg],
                id=layer.pipeline_name,
            )
            logger.info(
                "scheduled %s (%s): %s", layer.pipeline_name, path, layer.schedule
            )

    if not scheduler.get_jobs():
        raise config.ConfigError("no source configs found under sources/")

    logger.info("orchestrator starting, %d job(s)", len(scheduler.get_jobs()))
    scheduler.start()


if __name__ == "__main__":
    # startup is deliberately not forgiving: a malformed config here means some
    # pipeline would silently never run. Better to fail the container loudly
    # and crashloop than to come up scheduling three of four sources.
    try:
        main()
    except (config.ConfigError, OSError) as err:
        raise SystemExit(str(err)) from err
