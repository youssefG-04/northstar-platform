"""Scope rules for proposals, agreements and change orders (ADR-0014, ADR-0029).

Proposals and agreements carry an owner and an owning unit (the opportunity owner's), so the shared O, T and D rules
apply. Account managers (C) reach the documents of their client accounts. Change orders follow their agreement.
"""

from collections.abc import Callable

from django.db.models import Q

from contexts.iam.policy import Actor, register_scope
from contexts.org.application import scopes

from .infrastructure.models import Agreement, ChangeOrder, Proposal


def _account(actor: Actor) -> Q:
    return scopes.own(actor) | Q(company__account_manager_id=actor.membership_id)


RULES: dict[str, Callable[[Actor], Q]] = {
    "O": scopes.own, "T": scopes.team, "D": scopes.department, "C": _account,
}  # fmt: skip


def _through_agreement(rule: Callable[[Actor], Q]) -> Callable[[Actor], Q]:
    def change_order_rule(actor: Actor) -> Q:
        return Q(agreement__in=Agreement.objects.filter(rule(actor)))

    return change_order_rule


for scope, rule in RULES.items():
    register_scope(Proposal, scope, rule)
    register_scope(Agreement, scope, rule)
    register_scope(ChangeOrder, scope, _through_agreement(rule))
