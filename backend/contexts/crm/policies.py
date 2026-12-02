"""Scope rules for companies and contacts (USER_ROLES_AND_PERMISSIONS §6 legend; ADR-0014, ADR-0029).

Every CRM permission (`crm.companies`, `crm.pipeline`, `crm.reassign`, `crm.export`, `sales.reports`,
`sales.targets`) uses these rules. A contact is in scope when its company is; leads, opportunities and activities
carry their own owner and owning unit.

| Scope | Companies |
| --- | --- |
| A | every company (handled by the policy module) |
| O | companies the member owns |
| T | own companies, and companies whose owning unit is in the subtree of a unit the member leads or deputizes |
| D | as T, plus **unassigned** companies (owning unit outside every sales unit), for leaders of a sales department |
| C | companies the member is the account manager of |
| P | companies of the member's assigned projects. Projects arrive with S1.5; until then P matches nothing |
"""

from collections.abc import Callable

from django.db.models import Q

from contexts.iam.policy import Actor, register_scope
from contexts.org.application.queries import coverage

from .infrastructure.models import Activity, Company, Contact, Lead, Opportunity

READ = "crm.companies:read"
PIPELINE_READ = "crm.pipeline:read"
PIPELINE_MANAGE = "crm.pipeline:manage"
SETTINGS = "crm.settings:manage"
MANAGE = "crm.companies:manage"
REASSIGN = "crm.reassign:manage"
EXPORT = "crm.export:manage"
REPORTS = "sales.reports:read"


def _own(actor: Actor) -> Q:
    return Q(owner_id=actor.membership_id)


def _team(actor: Actor) -> Q:
    return _own(actor) | Q(owning_unit_id__in=coverage(actor, "T").unit_ids)


def _department(actor: Actor) -> Q:
    cov = coverage(actor, "D")
    query = _own(actor) | Q(owning_unit_id__in=cov.unit_ids)
    if cov.unassigned:
        query |= Q(owning_unit__isnull=True) | ~Q(owning_unit_id__in=cov.sales_unit_ids)
    return query


def _account(actor: Actor) -> Q:
    return Q(account_manager_id=actor.membership_id)


def _through_company(rule: Callable[[Actor], Q]) -> Callable[[Actor], Q]:
    def contact_rule(actor: Actor) -> Q:
        return Q(company__in=Company.objects.filter(rule(actor)))

    return contact_rule


for scope, rule in (("O", _own), ("T", _team), ("D", _department), ("C", _account)):
    register_scope(Company, scope, rule)
    register_scope(Contact, scope, _through_company(rule))


# Leads, opportunities and activities carry their own owner and owning unit (the same stamp as companies), so the
# O, T and D rules are shared. Account managers (C) reach opportunities and activities of their client accounts.
for scope, rule in (("O", _own), ("T", _team), ("D", _department)):
    for model in (Lead, Opportunity, Activity):
        register_scope(model, scope, rule)
# Account managers (C): opportunities and activities of their client accounts, plus the leads, opportunities and
# activities they own themselves (a lead belongs to no client account yet).
register_scope(Lead, "C", _own)
register_scope(Opportunity, "C", lambda actor: _own(actor) | Q(company__account_manager_id=actor.membership_id))
register_scope(
    Activity,
    "C",
    lambda actor: (
        _own(actor)
        | Q(company__account_manager_id=actor.membership_id)
        | Q(opportunity__company__account_manager_id=actor.membership_id)
    ),
)
