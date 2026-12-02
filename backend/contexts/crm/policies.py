"""Scope rules for companies and contacts (USER_ROLES_AND_PERMISSIONS §6, legend; ADR-0014).

Both resources use the `crm.companies` capability. A contact is in scope when its company is.

| Scope | Companies |
| --- | --- |
| A | every company (handled by the policy module) |
| O | companies the member owns |
| T | companies owned by the member's teams. Teams arrive with S1.1; until then T resolves to the member's own
|   | companies, a strict subset of the final rule, so it never grants more than specified |
| C | companies the member is the account manager of |
| P | companies of the member's assigned projects. Projects arrive with S1.5; until then P matches nothing |
"""

from collections.abc import Callable

from django.db.models import Q

from contexts.iam.policy import Actor, register_scope

from .infrastructure.models import Company, Contact

READ = "crm.companies:read"
MANAGE = "crm.companies:manage"


def _own(actor: Actor) -> Q:
    return Q(owner_id=actor.membership_id)


def _account(actor: Actor) -> Q:
    return Q(account_manager_id=actor.membership_id)


def _through_company(rule: Callable[[Actor], Q]) -> Callable[[Actor], Q]:
    def contact_rule(actor: Actor) -> Q:
        return Q(company__in=Company.objects.filter(rule(actor)))

    return contact_rule


for scope, rule in (("O", _own), ("T", _own), ("C", _account)):
    register_scope(Company, scope, rule)
    register_scope(Contact, scope, _through_company(rule))
