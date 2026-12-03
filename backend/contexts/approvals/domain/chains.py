"""Approval chains (S1.2; A-7, A-8, SOD-1): pure rules for validating a chain, choosing the steps that apply to a
request, and deciding a step. Who the approvers are is resolved by the application layer."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

RELATIONAL = ("manager", "team_lead", "department_head")  # relative to the requester
OPERATORS = ("gt", "gte", "lt", "lte", "eq")
DECISIONS = ("approve", "reject", "return")
MAX_STEPS = 8


class ChainError(ValueError):
    """The message is the error code."""


@dataclass(frozen=True)
class Condition:
    field: str
    op: str
    value: float

    def holds(self, attributes: Mapping[str, Any]) -> bool:
        actual = attributes.get(self.field)
        if not isinstance(actual, int | float):
            return False
        return {
            "gt": actual > self.value, "gte": actual >= self.value, "lt": actual < self.value,
            "lte": actual <= self.value, "eq": actual == self.value,
        }[self.op]  # fmt: skip


@dataclass(frozen=True)
class StepSpec:
    """`rules` are alternatives tried in order (e.g. the manager, else the team lead); the step applies when every
    condition holds."""

    rules: tuple[str, ...]
    when: tuple[Condition, ...] = ()
    sla_hours: int | None = None


def check_rule(rule: str) -> str:
    kind, _, arg = rule.partition(":")
    if kind in RELATIONAL and not arg:
        return rule
    if kind in ("role", "person", "permission") and arg:
        return rule
    raise ChainError("invalid_rule")


def parse_steps(raw: Sequence[Mapping[str, Any]]) -> tuple[StepSpec, ...]:
    if not 1 <= len(raw) <= MAX_STEPS:
        raise ChainError("invalid_steps")
    steps = []
    for item in raw:
        rules = tuple(check_rule(str(r)) for r in item.get("rules") or [])
        if not rules:
            raise ChainError("invalid_rule")
        conditions = []
        for c in item.get("when") or []:
            if c.get("op") not in OPERATORS or not str(c.get("field") or "").isidentifier():
                raise ChainError("invalid_condition")
            try:
                conditions.append(Condition(str(c["field"]), str(c["op"]), float(c["value"])))
            except (KeyError, TypeError, ValueError):
                raise ChainError("invalid_condition") from None
        sla = item.get("sla_hours")
        if sla is not None and not 1 <= int(sla) <= 24 * 30:
            raise ChainError("invalid_sla")
        steps.append(StepSpec(rules, tuple(conditions), int(sla) if sla is not None else None))
    return tuple(steps)


def applicable(steps: Sequence[StepSpec], attributes: Mapping[str, Any]) -> list[StepSpec]:
    """The steps of a chain that apply to a request; a chain where none applies is refused (nothing would approve)."""
    chosen = [s for s in steps if all(c.holds(attributes) for c in s.when)]
    if not chosen:
        raise ChainError("no_applicable_step")
    return chosen


def serialize(steps: Sequence[StepSpec]) -> list[dict[str, Any]]:
    return [
        {"rules": list(s.rules), "when": [{"field": c.field, "op": c.op, "value": c.value} for c in s.when],
         "sla_hours": s.sla_hours}
        for s in steps
    ]  # fmt: skip


def check_decision(decision: str, allowed: Sequence[str], comment: str, comment_required: Sequence[str]) -> None:
    if decision not in DECISIONS or decision not in allowed:
        raise ChainError("invalid_decision")
    if decision in comment_required and not comment.strip():
        raise ChainError("comment_required")
