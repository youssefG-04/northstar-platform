"""Who sees and decides which expenses (USER_ROLES section 6: "submit / approve", O / A, D, T, P, C).

O = one's own; T and D = of people placed below a unit one leads; P = on projects one manages; C = on projects of one's
client accounts."""

from collections.abc import Callable

from django.db.models import Q

from contexts.delivery.application import facts as delivery
from contexts.iam.policy import Actor, register_scope
from contexts.org.application.queries import coverage, members_of

from .infrastructure.models import Expense

SUBMIT = "finance.expenses:submit"
APPROVE = "finance.expenses:approve"
READ = "finance.expenses:read"


def _expenses(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        if scope == "O":
            return Q(membership_id=actor.membership_id)
        if scope in ("T", "D"):
            return Q(membership_id__in=members_of(coverage(actor, scope).unit_ids))
        projects = (delivery.managed_projects if scope == "P" else delivery.client_projects)(actor.membership_id)
        return Q(project_id__in=projects)

    return rule


for _scope in ("O", "T", "D", "P", "C"):
    register_scope(Expense, _scope, _expenses(_scope))
