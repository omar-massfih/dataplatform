"""Cron-based orchestrator for sources/*.yaml.

Runs forever in a single process, firing each source YAML on its own
`schedule` (a standard 5-field cron expression):

    python orchestrator.py

Every sources/*.yaml must declare a `schedule` field and `enabled: true` to be
picked up — sources are opt-in, so a missing or false `enabled` is skipped.
One source failing (bad config, API error, etc.) is logged and does not stop
the others.
"""

from __future__ import annotations

import glob
import logging
import os

import yaml
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from run import run_config

SOURCES_DIR = os.path.join(os.path.dirname(__file__), "sources")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("orchestrator")


def _run_job(path: str) -> None:
    try:
        run_config(path)
    except SystemExit as exc:
        logger.error("%s: %s", path, exc.code)
    except Exception:
        logger.exception("%s: pipeline failed", path)


def main() -> None:
    scheduler = BlockingScheduler()

    for path in sorted(glob.glob(os.path.join(SOURCES_DIR, "*.yaml"))):
        with open(path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)

        if not cfg.get("enabled", False):
            logger.info("skipping %s (%s): disabled", cfg["pipeline_name"], path)
            continue

        schedule = cfg.get("schedule")
        if not schedule:
            raise SystemExit(f"{path}: missing required 'schedule' field")

        scheduler.add_job(
            _run_job,
            trigger=CronTrigger.from_crontab(schedule),
            args=[path],
            id=cfg["pipeline_name"],
        )
        logger.info("scheduled %s (%s): %s", cfg["pipeline_name"], path, schedule)

    if not scheduler.get_jobs():
        raise SystemExit("no source configs found under sources/")

    logger.info("orchestrator starting, %d job(s)", len(scheduler.get_jobs()))
    scheduler.start()


if __name__ == "__main__":
    main()
