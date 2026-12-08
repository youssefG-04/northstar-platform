"""Daily jobs of the approvals engine (kernel/schedule.py)."""

from datetime import date

from kernel import clock
from kernel.schedule import daily

from .application.engine import remind_overdue


@daily("approvals.remind_overdue")
def overdue(day: date) -> int:
    """One reminder per step past its due time, as of now (idempotent: a step is reminded once)."""
    return remind_overdue(clock.now())
