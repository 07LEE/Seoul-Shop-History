"""Collector loop: fetch and aggregate again every COLLECT_EVERY_DAYS days at COLLECT_HOUR (COLLECT_TZ).

Collecting locks the business tables for a few minutes, so it runs at night. Run with `python -m app.scheduler`.
"""

import logging
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app import collect
from app.config import ScheduleSettings
from app.db import engine

log = logging.getLogger(__name__)

LAST_FETCH = text("SELECT max(fetched_at) FROM license_raw")


def next_run(last: datetime | None, now: datetime, every_days: int, hour: int) -> datetime:
    """The next time at `hour` that is in the future and at least `every_days` days after the day of `last`.

    `now` and `last` must be in the schedule's time zone.
    """
    soonest = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if soonest <= now:
        soonest += timedelta(days=1)
    if last is None:
        return soonest
    due = last.replace(hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=every_days)
    return max(due, soonest)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    cfg = ScheduleSettings()
    tz = ZoneInfo(cfg.collect_tz)
    while True:
        with engine.connect() as conn:
            last = conn.execute(LAST_FETCH).scalar()
        at = next_run(last and last.astimezone(tz), datetime.now(tz), cfg.collect_every_days, cfg.collect_hour)
        log.info("Next collection at %s", at.isoformat())
        while (wait := (at - datetime.now(tz)).total_seconds()) > 0:
            time.sleep(min(wait, 3600))
        try:
            collect.run()
        except Exception:
            # Keep the loop alive; the next round tries again.
            log.exception("Collection failed")


if __name__ == "__main__":
    main()
