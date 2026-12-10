"""What the organization's plan allows, and what it uses (S1.12 part 1; FR-TEN-03).

- **Enforced at the API:** the kernel asks (kernel/entitlements.py) and this answers. A feature left out of the plan
  is refused with `entitlement.not_in_plan`: the AI routes, and the client portal (its own routes, the portal users
  and brand, sending work to the client). A limit reached refuses the one thing that would pass it: an invitation or
  a reactivation past the seats, an upload past the storage.
- **Set by hand in R1** by the platform operator (`manage.py set_plan`), audited, never by the tenant.
- **Shown to the tenant** in Settings, Subscription: the plan, what it includes, and seats and storage used.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from contexts.files.services import stored_bytes
from contexts.iam import directory
from kernel import audit, clock
from kernel.problems import Problem

from ..domain import plans
from ..infrastructure.models import Subscription


def _row() -> Subscription | None:
    return Subscription.objects.first()


def current() -> plans.Entitlements:
    row = _row()
    if row is None:
        return plans.entitlements(plans.DEFAULT_PLAN, "active", seats=None, storage_gb=None, without=[])
    return plans.entitlements(row.plan, row.status, seats=row.seats, storage_gb=row.storage_gb, without=row.without)


def used(limit: str) -> int:
    return directory.seats_taken() if limit == plans.SEATS else stored_bytes()


class Answers:
    """The kernel's provider: asked inside a tenant's context, so it reads that organization's plan."""

    def features(self) -> list[str]:
        return list(current().features)

    def has(self, feature: str) -> bool:
        return feature not in plans.FEATURES or feature in current().features

    def room(self, limit: str, adding: int) -> bool:
        return limit not in plans.LIMITS or current().room(limit, used(limit), adding)


@dataclass(frozen=True)
class SubscriptionView:
    plan: str
    status: str
    ends_on: date | None
    features: list[str]
    seats: int
    seats_used: int
    storage_bytes: int
    storage_used: int


def view() -> SubscriptionView:
    e, row = current(), _row()
    return SubscriptionView(
        e.plan, e.status, row.ends_on if row else None, list(e.features), e.seats, used(plans.SEATS),
        e.storage_bytes, used(plans.STORAGE),
    )  # fmt: skip


def set_plan(changes: dict[str, Any]) -> Subscription:
    """The operator's change (no member makes it); every value is checked and the change audited."""
    errors = []
    if "plan" in changes and changes["plan"] not in plans.PLANS:
        errors.append({"field": "plan", "code": "plan.unknown"})
    if "status" in changes and changes["status"] not in plans.STATUSES:
        errors.append({"field": "status", "code": "status.unknown"})
    if "without" in changes and not set(changes["without"]) <= set(plans.FEATURES):
        errors.append({"field": "without", "code": "feature.unknown"})
    if errors:
        raise Problem("validation.invalid", errors=errors)
    row = _row() or Subscription()
    before = {k: getattr(row, k) for k in changes}
    for key, value in changes.items():
        setattr(row, key, value)
    row.changed_at = clock.now()
    row.save()
    audit.record("subscription.changed", "subscription", row.id,
                 {k: [str(before[k]), str(v)] for k, v in changes.items()})  # fmt: skip
    return row
