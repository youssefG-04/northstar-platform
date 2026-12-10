"""The built-in automations (S1.11 part 4; FR-AUT-01): what each one watches and when it speaks. Pure Python.

They only tell people: a notification in the app and an e-mail, never a change to a record. Each speaks once per
subject and period (a key below), so a day that runs twice, or a rule that still holds tomorrow, says nothing new.
The thresholds are fixed in R1; turning an automation off is the only setting (S1.11 decision 16).
"""

from dataclasses import dataclass
from datetime import date

DEADLINE_RISK = "deadline_risk"
TIMESHEET_REMINDERS = "timesheet_reminders"
BUDGET_THRESHOLDS = "budget_thresholds"
OVERDUE_INVOICES = "overdue_invoices"
RENEWAL_REMINDERS = "renewal_reminders"
STALE_DEALS = "stale_deals"
KEYS = (DEADLINE_RISK, TIMESHEET_REMINDERS, BUDGET_THRESHOLDS, OVERDUE_INVOICES, RENEWAL_REMINDERS, STALE_DEALS)

QUIET_DAYS = 14  # a deal with nothing done on it for this long is stale
LATE_STAGES = (1, 15, 30, 60, 90)  # days past due at which an unpaid invoice is raised again
HIGH, MEDIUM = 40, 15  # deadline-risk points


@dataclass(frozen=True)
class Risk:
    level: str  # "high" | "medium"
    points: int


def deadline_risk(
    *, today: date, due_date: date, open_tasks: int, overdue_tasks: int, late_milestones: int, high_risks: int
) -> Risk | None:
    """Rule-based points from what is late, with no forecast: 10 a late task (at most 40), 30 when the project's own
    due date has passed with work open, 8 a late milestone, 8 an open high risk. 40 or more is high, 15 medium."""
    points = (
        min(40, 10 * overdue_tasks)
        + (30 if due_date < today and open_tasks else 0)
        + 8 * late_milestones
        + 8 * high_risks
    )
    if points >= HIGH:
        return Risk("high", points)
    return Risk("medium", points) if points >= MEDIUM else None


def late_stage(due_date: date, today: date) -> int | None:
    """The furthest reminder stage an unpaid invoice has reached (1, 15, 30, 60 or 90 days late), or None."""
    late = (today - due_date).days
    reached = [stage for stage in LATE_STAGES if late >= stage]
    return reached[-1] if reached else None


def week_of(day: date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02}"
