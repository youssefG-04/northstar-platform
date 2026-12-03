"""Time rules (S1.6a), pure Python.

- D-8 time is logged only for the task's assignee, by them or the project's manager; an entry is more than zero
  minutes, and a person's entries on one day total at most 24 hours.
- N-3 a submitted timesheet is read-only and an approved one is locked; reopening needs a reason (and is audited).
"""

import math
from dataclasses import dataclass
from datetime import datetime

TIMESHEET_STATUSES = ("open", "submitted", "approved", "rejected")
EDITABLE = frozenset({"open", "rejected"})
MAX_DAY_MINUTES = 24 * 60
MIN_REASON = 3

# action -> (from states, to state)
TRANSITIONS: dict[str, tuple[frozenset[str], str]] = {
    "submit": (frozenset({"open", "rejected"}), "submitted"),
    "recall": (frozenset({"submitted"}), "open"),
    "approve": (frozenset({"submitted"}), "approved"),
    "reject": (frozenset({"submitted"}), "rejected"),
    "reopen": (frozenset({"approved"}), "open"),
}


class RuleError(ValueError):
    """The message is the error code."""


@dataclass(frozen=True)
class LoggingFacts:
    task_has_assignee: bool
    actor_is_assignee: bool
    actor_manages_project: bool


def may_log(facts: LoggingFacts) -> bool:
    """D-8: for the assignee, by them or their project manager."""
    return facts.task_has_assignee and (facts.actor_is_assignee or facts.actor_manages_project)


def check_minutes(minutes: int) -> None:
    """0 removes an entry; anything else is more than 0 and at most a day."""
    if not 0 <= minutes <= MAX_DAY_MINUTES:
        raise RuleError("invalid_minutes")


def check_day_total(other_minutes: int, minutes: int) -> None:
    """D-8: a person's entries on one day total at most 24 hours."""
    if other_minutes + minutes > MAX_DAY_MINUTES:
        raise RuleError("day_over_24h")


def editable(status: str) -> bool:
    """N-3: entries change only while the week is open or was sent back."""
    return status in EDITABLE


def transition(status: str, action: str) -> str:
    allowed, target = TRANSITIONS[action]
    if status not in allowed:
        raise RuleError("invalid_transition")
    return target


def check_reason(reason: str) -> str:
    """N-3: reopening an approved week needs a reason."""
    cleaned = reason.strip()
    if len(cleaned) < MIN_REASON:
        raise RuleError("reason_required")
    return cleaned


def elapsed_minutes(started: datetime, stopped: datetime) -> int:
    """A timer's time in whole minutes, rounded up; at least one."""
    return max(1, math.ceil((stopped - started).total_seconds() / 60))
