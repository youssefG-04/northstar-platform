"""Delivery rules (S1.5a): task states with one finished state (fixes TD-16), dependency integrity (D-4), what
blocks closing a project (L-12), deliverable workflow fields (D-7), campaign activity (D-10) and team-first
assignment (D-1). Pure Python: the application layer supplies the facts."""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

# backlog: no assignee yet; in_review: waiting for the quality approval (D-5); done is the only finished state.
TASK_STATUSES = ("backlog", "to_do", "in_progress", "in_review", "done", "cancelled")
OPEN_TASK = ("backlog", "to_do", "in_progress", "in_review")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "backlog": ("to_do", "cancelled"),
    "to_do": ("in_progress", "backlog", "cancelled"),
    "in_progress": ("in_review", "to_do", "cancelled"),
    "in_review": ("in_progress",),  # done only through the quality approval; back to work when returned
    "done": ("in_progress",),  # reopened (by a supervisor)
    "cancelled": ("to_do",),
}
PRIORITIES = ("low", "medium", "high", "urgent")
PROJECT_STATUSES = ("planning", "active", "on_hold", "closed", "cancelled")
DELIVERABLE_STATUSES = ("draft", "in_review", "changes_requested", "approved")
CLIENT_REVIEW_STATUSES = ("open", "approved", "changes_requested", "withdrawn")
FIELD_KINDS = ("text", "long_text", "date", "number", "url", "choice")
SEVERITIES = ("low", "medium", "high")
CAMPAIGN_STATUSES = ("planned", "active", "paused", "ended")


class RuleError(ValueError):
    """The message is the error code."""


def check_transition(current: str, target: str) -> None:
    if target not in TASK_STATUSES:
        raise RuleError("invalid_choice")
    if target == "done":
        raise RuleError("quality_approval_required")  # D-5: done is reached only by approval
    if target not in TRANSITIONS.get(current, ()):
        raise RuleError("invalid_transition")


def creates_cycle(task: uuid.UUID, depends_on: uuid.UUID, edges: Mapping[uuid.UUID, Iterable[uuid.UUID]]) -> bool:
    """D-4: adding task -> depends_on closes a loop if depends_on already (transitively) depends on task."""
    if task == depends_on:
        return True
    seen, stack = set(), [depends_on]
    while stack:
        current = stack.pop()
        if current == task:
            return True
        if current in seen:
            continue
        seen.add(current)
        stack.extend(edges.get(current, ()))
    return False


def open_prerequisites(statuses: Mapping[uuid.UUID, str], prerequisites: Iterable[uuid.UUID]) -> list[uuid.UUID]:
    """D-4: a task is finished only when what it depends on is finished."""
    return [p for p in prerequisites if statuses.get(p) not in ("done", "cancelled")]


@dataclass(frozen=True)
class Blockers:
    open_tasks: int
    unapproved_deliverables: int
    open_milestones: int

    @property
    def any(self) -> bool:
        return bool(self.open_tasks or self.unapproved_deliverables or self.open_milestones)


@dataclass(frozen=True)
class FieldSpec:
    key: str
    kind: str
    required: bool
    choices: tuple[str, ...] = ()


def check_field_specs(raw: Sequence[Mapping[str, Any]]) -> tuple[FieldSpec, ...]:
    specs, keys = [], set()
    for item in raw:
        key = str(item.get("key") or "")
        if not key.isidentifier() or len(key) > 40 or key in keys:
            raise RuleError("invalid_key")
        kind = str(item.get("kind") or "")
        if kind not in FIELD_KINDS:
            raise RuleError("invalid_choice")
        choices = tuple(str(c) for c in item.get("choices") or [])
        if (kind == "choice") != bool(choices):
            raise RuleError("invalid_options")
        keys.add(key)
        specs.append(FieldSpec(key, kind, bool(item.get("required")), choices))
    if len(specs) > 30:
        raise RuleError("too_many_fields")
    return tuple(specs)


def missing_fields(specs: Sequence[FieldSpec], values: Mapping[str, Any]) -> list[str]:
    """D-7: the required workflow fields that are empty (named, so the submitter knows what to fill)."""
    return [s.key for s in specs if s.required and values.get(s.key) in (None, "", [])]


def check_campaign(status: str, end: date, today: date, extension_reason: str) -> None:
    """D-10: an active campaign past its end date needs a reason to stay active."""
    if status not in CAMPAIGN_STATUSES:
        raise RuleError("invalid_choice")
    if status == "active" and end < today and not extension_reason.strip():
        raise RuleError("extension_reason_required")


@dataclass(frozen=True)
class AssignmentFacts:
    """What decides whether `assigner` may give a task to `assignee` (D-1, team-first)."""

    organization_wide: bool  # delivery.tasks:assign at A
    is_project_manager: bool  # the assigner manages the task's project
    assignee_is_project_member: bool
    assignee_in_led_units: bool  # the assignee's home unit is below a unit the assigner leads
    assigner_is_assignee: bool


def may_assign(facts: AssignmentFacts) -> bool:
    if facts.organization_wide:
        return True
    if facts.is_project_manager and facts.assignee_is_project_member:
        return True  # the project's manager staffs the project across teams
    return facts.assignee_in_led_units and not facts.assigner_is_assignee  # team-first: one's own team
