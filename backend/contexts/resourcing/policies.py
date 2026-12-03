"""Scope rules for timesheets (USER_ROLES §6: time "own entry / approve", O / T / D / P / C / A).

O = one's own weeks; T and D = the weeks of people placed below a unit one leads; P = weeks with time on a project
one manages; C = weeks with time on a project of one's client accounts. The same rules serve reading
(`time:read`) and deciding (`time:approve`); deciding one's own week is refused by the approvals engine (SOD-1).
"""

from collections.abc import Callable

from django.db.models import Q

from contexts.delivery.application import facts as delivery
from contexts.iam.policy import Actor, register_scope
from contexts.org.application.queries import coverage, members_of

from .infrastructure.models import TimeEntry, Timesheet

TIME_ENTRY = "time:entry"
TIME_APPROVE = "time:approve"
TIME_READ = "time:read"


def _sheets(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        if scope == "O":
            return Q(membership_id=actor.membership_id)
        if scope in ("T", "D"):
            return Q(membership_id__in=members_of(coverage(actor, scope).unit_ids))
        projects = (delivery.managed_projects if scope == "P" else delivery.client_projects)(actor.membership_id)
        return Q(id__in=TimeEntry.objects.filter(project_id__in=projects).values("timesheet_id"))

    return rule


for _scope in ("O", "T", "D", "P", "C"):
    register_scope(Timesheet, _scope, _sheets(_scope))
