"""Cron-based orchestrator for sources/*.yaml.

Runs forever in a single process, firing each pipeline on its own `schedule`:

    python orchestrator.py

A file with multiple layers gets one independent job per layer, not one job
per file, since layers can need different cadences. Every pipeline must
declare `schedule` and `enabled: true` — sources are opt-in. One pipeline failing doesn't stop the others.
"""

from __future__ import annotations

import glob
import logging
import os

import yaml
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from run import ConfigError, iter_pipelines, run_pipeline

SOURCES_DIR = os.path.join(os.path.dirname(__file__), "sources")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("orchestrator")


def _run_job(cfg: dict, path: str, silver_cfg: dict | None) -> None:
    """A scheduled job is its own boundary, which is what earns the broad
    catch: one pipeline failing has a valid alternative — log it and let the
    others keep their schedule — where letting it escape would kill them all.
    The next tick retries, so nothing is lost by not exiting.
    """
    try:
        run_pipeline(cfg, path, silver_cfg)
    except Exception:
        logger.exception("%s: pipeline failed", path)


def main() -> None:
    scheduler = BlockingScheduler()

    for path in sorted(glob.glob(os.path.join(SOURCES_DIR, "*.yaml"))):
        with open(path, encoding="utf-8") as f:
            doc = yaml.safe_load(f)

        for cfg, silver_cfg in iter_pipelines(doc, path):
            if not cfg.get("enabled", False):
                logger.info("skipping %s (%s): disabled", cfg["pipeline_name"], path)
                continue

            schedule = cfg.get("schedule")
            if not schedule:
                raise ConfigError(f"{path}: missing required 'schedule' field")

            scheduler.add_job(
                _run_job,
                trigger=CronTrigger.from_crontab(schedule),
                args=[cfg, path, silver_cfg],
                id=cfg["pipeline_name"],
            )
            logger.info("scheduled %s (%s): %s", cfg["pipeline_name"], path, schedule)

    if not scheduler.get_jobs():
        raise ConfigError("no source configs found under sources/")

    logger.info("orchestrator starting, %d job(s)", len(scheduler.get_jobs()))
    scheduler.start()


if __name__ == "__main__":
    # startup is deliberately not forgiving: a malformed config here means some
    # pipeline would silently never run. Better to fail the container loudly
    # and crashloop than to come up scheduling three of four sources.
    try:
        main()
    except (ConfigError, OSError, yaml.YAMLError) as err:
        raise SystemExit(str(err)) from err
