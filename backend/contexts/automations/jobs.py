"""The daily automations (kernel/schedule.py): one job each, so one that fails is retried on its own."""

from datetime import date

from kernel.schedule import daily

from .application.automations import DAILY, run

for _key in DAILY:

    def _job(day: date, key: str = _key) -> int:
        return run(key, day)

    daily(f"automations.{_key}")(_job)
