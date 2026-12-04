"""Booking rules (S1.6b), pure Python.

- A booking plans minutes in one week for a person or, until someone is found, a job role; on a project or on a deal.
- N-11 confirmed and tentative demand are never added together. Work on a deal is always tentative; it becomes
  confirmed only when it moves to a project.
- N-12 approved leave lowers capacity. Work that only fits by using someone's leave needs a stated reason.
"""

import uuid
from dataclasses import dataclass

CONFIDENCE = ("confirmed", "tentative")
MAX_WEEK_MINUTES = 7 * 24 * 60
MAX_WEEKS = 26
MIN_REASON = 3


class BookingError(ValueError):
    """The message is the error code; `field` names the input at fault."""

    def __init__(self, field: str, code: str) -> None:
        super().__init__(code)
        self.field = field


@dataclass(frozen=True)
class Plan:
    membership_id: uuid.UUID | None
    job_role_id: uuid.UUID | None
    project_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    confidence: str
    minutes: int


def check_plan(plan: Plan) -> None:
    if (plan.membership_id is None) == (plan.job_role_id is None):
        raise BookingError("membership_id", "person_or_role")
    if (plan.project_id is None) == (plan.opportunity_id is None):
        raise BookingError("project_id", "project_or_deal")
    if plan.confidence not in CONFIDENCE:
        raise BookingError("confidence", "invalid")
    if plan.opportunity_id is not None and plan.confidence != "tentative":  # N-11
        raise BookingError("confidence", "deal_is_tentative")
    if not 0 < plan.minutes <= MAX_WEEK_MINUTES:
        raise BookingError("minutes", "invalid_minutes")


def check_weeks(weeks: int) -> None:
    if not 1 <= weeks <= MAX_WEEKS:
        raise BookingError("weeks", "too_many_weeks")


def over(booked: int, capacity: int) -> bool:
    """More than 100%: any work in a week without capacity, too."""
    return booked > capacity


def check_leave(booked: int, capacity: int, leave: int, reason: str) -> None:
    """N-12: `booked` (one confidence, this plan included) exceeds what is left after approved leave."""
    if leave > 0 and over(booked, capacity) and len(reason.strip()) < MIN_REASON:
        raise BookingError("override_reason", "on_leave")


def utilization(booked: int, capacity: int) -> int | None:
    """Percent of capacity, rounded; None when there is no capacity that week."""
    return None if capacity <= 0 else round(booked * 100 / capacity)
