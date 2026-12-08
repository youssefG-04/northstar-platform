"""Sales targets and performance (ADR-0029: `sales.targets`, `sales.reports`).

- Targets are monthly, per unit or per person, in one currency. They are set by a leader for the units and people
  below them, never for themselves or for a unit they lead (Salesforce: managers can't edit their own quotas).
- Performance credits each closed opportunity to the team and owner **at the time it closed** (`closed_unit`,
  `closed_owner`), so history stays true after people and teams move. Which rows are counted is the reader's scope.
- Amounts are never summed across currencies.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from django.db import models

from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.pipeline import CURRENCY, MAX_MINOR
from ..domain.records import FieldError
from ..infrastructure.models import Opportunity, SalesTarget
from .common import invalid, plain

TARGETS_MANAGE = "sales.targets:manage"
TARGETS_READ = "sales.targets:read"
REPORTS = "sales.reports:read"


def month_start(value: str) -> date:
    """'2027-03' or '2027-03-17' -> 2027-03-01."""
    try:
        parsed = date.fromisoformat(value + "-01" if len(value) == 7 else value)
    except ValueError:
        raise invalid([FieldError("month", "invalid_date")]) from None
    return parsed.replace(day=1)


def _next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def _reach(actor: Actor, permission: str) -> tuple[bool, set[uuid.UUID], set[uuid.UUID], set[uuid.UUID]]:
    """(everything, covered units, people in them, units the actor leads) for a targets permission."""
    scopes = actor.scopes(permission)
    if "A" in scopes:
        return True, set(), set(), set()
    units: set[uuid.UUID] = set()
    for scope in scopes & {"T", "D"}:
        units |= org.coverage(actor, scope).unit_ids
    led = {u.id for u in org.led_units(actor.membership_id)}
    people = org.members_of(units) if units else set()
    return False, units, people, led


def set_target(
    actor: Actor, *, month: str, unit_id: uuid.UUID | None, member_id: uuid.UUID | None, amount_minor: int | None,
    currency: str,
) -> None:  # fmt: skip
    """Create, change or (amount None) remove a target."""
    if (unit_id is None) == (member_id is None):
        raise invalid([FieldError("unit_id", "one_subject")])
    if not CURRENCY.match(currency):
        raise invalid([FieldError("currency", "invalid_currency")])
    if amount_minor is not None and not 0 <= amount_minor <= MAX_MINOR:
        raise invalid([FieldError("amount_minor", "invalid")])
    if unit_id is not None and unit_id not in org.unit_refs([unit_id]):
        raise Problem("not_found")
    if member_id is not None and not directory.members([member_id]):
        raise Problem("not_found")
    if member_id == actor.membership_id:
        raise Problem("policy.forbidden", "Your own target is set by your manager.")
    everything, units, people, led = _reach(actor, TARGETS_MANAGE)
    if not everything:
        if unit_id is not None and (unit_id not in units):
            raise Problem("not_found")
        if unit_id is not None and unit_id in led:
            raise Problem("policy.forbidden", "The target of a unit you lead is set above you.")
        if member_id is not None and member_id not in people:
            raise Problem("not_found")
    if member_id is not None and member_id not in directory.active_staff([member_id]):
        raise invalid([FieldError("member_id", "invalid_member")])
    start = month_start(month)
    existing = (
        SalesTarget.objects.select_for_update()
        .filter(month=start, unit_id=unit_id, member_id=member_id, currency=currency)
        .first()
    )
    if amount_minor is None:
        if existing:
            existing.delete()
    elif existing:
        existing.amount_minor, existing.set_by_id, existing.updated_at = amount_minor, actor.membership_id, clock.now()
        existing.save()
    else:
        SalesTarget(
            month=start, unit_id=unit_id, member_id=member_id, amount_minor=amount_minor, currency=currency,
            set_by_id=actor.membership_id,
        ).save(force_insert=True)  # fmt: skip
    audit.record(
        "sales.target.set", "sales_target", str(unit_id or member_id),
        plain({"month": start.isoformat(), "amount_minor": amount_minor, "currency": currency}),
        actor_id=actor.identity_id,
    )  # fmt: skip


@dataclass
class Line:
    subject_id: uuid.UUID | None  # unit or person; None = unassigned
    won_count: int = 0
    lost_count: int = 0
    won_minor: dict[str, int] = field(default_factory=dict)
    pipeline_weighted_minor: dict[str, int] = field(default_factory=dict)
    target_minor: dict[str, int] = field(default_factory=dict)


def performance(actor: Actor, month: str, by: Literal["unit", "member"] = "unit") -> list[Line]:
    """Results for one month, over exactly the opportunities the reader's `sales.reports` scope allows."""
    start = month_start(month)
    end = _next_month(start)
    visible = Opportunity.objects.filter(scope_filter(actor, REPORTS, Opportunity))
    credited = "closed_unit_id" if by == "unit" else "closed_owner_id"
    current = "owning_unit_id" if by == "unit" else "owner_id"
    lines: dict[uuid.UUID | None, Line] = {}

    def line(key: uuid.UUID | None) -> Line:
        return lines.setdefault(key, Line(key))

    closed = visible.filter(actual_close__gte=start, actual_close__lt=end)
    for row in closed.values(credited, "stage__outcome", "currency").annotate(
        n=models.Count("id"), total=models.Sum("value_minor")
    ):
        item = line(row[credited])
        if row["stage__outcome"] == "won":
            item.won_count += row["n"]
            item.won_minor[row["currency"]] = item.won_minor.get(row["currency"], 0) + int(row["total"] or 0)
        elif row["stage__outcome"] == "lost":
            item.lost_count += row["n"]
    weighted = models.ExpressionWrapper(
        models.F("value_minor") * models.F("probability") / 100, models.BigIntegerField()
    )
    for row in visible.filter(stage__outcome="open").values(current, "currency").annotate(total=models.Sum(weighted)):
        item = line(row[current])
        item.pipeline_weighted_minor[row["currency"]] = int(row["total"] or 0)
    everything, units, people, _ = _reach(actor, TARGETS_READ)
    targets = SalesTarget.objects.filter(month=start).exclude(
        **{"unit__isnull" if by == "unit" else "member__isnull": True}
    )
    if not everything:
        own = {actor.membership_id} if actor.scopes(TARGETS_READ) else set()
        targets = targets.filter(models.Q(unit_id__in=units) | models.Q(member_id__in=people | own))
    for target in targets:
        key = target.unit_id if by == "unit" else target.member_id
        if key in lines or everything or key in units | people | {actor.membership_id}:
            line(key).target_minor[target.currency] = target.amount_minor
    return sorted(lines.values(), key=lambda li: (li.subject_id is None, str(li.subject_id)))


@dataclass
class Results:
    won_count: int = 0
    lost_count: int = 0
    won_minor: dict[str, int] = field(default_factory=dict)
    target_minor: dict[str, int] = field(default_factory=dict)  # the targets of the people one may see


def results(actor: Actor, first: date, last: date) -> Results:
    """Won and lost deals and the people's targets over whole months, from the monthly performance report."""
    out = Results()
    month = first.replace(day=1)
    while month <= last:
        for line in performance(actor, month.strftime("%Y-%m"), by="member"):
            out.won_count += line.won_count
            out.lost_count += line.lost_count
            for target, source in ((out.won_minor, line.won_minor), (out.target_minor, line.target_minor)):
                for currency, amount in source.items():
                    target[currency] = target.get(currency, 0) + amount
        month = _next_month(month)
    return out
