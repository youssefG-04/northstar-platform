"""Who sees which analytics rows (USER_ROLES §6). The rows follow their sources:

- profitability (`finance.cost`): A = everything; D and T = projects owned by a unit one leads; P = projects one
  manages; C = projects and agreements of one's client accounts. Cost and margin also need the `COST` class.
- budget and allowance burn: project budgets follow `delivery.projects`, retainer allowances `commercial.contracts`.
- utilization (`resourcing.schedule`): A = everyone; D and T = people placed below a unit one leads; P = the people on
  projects one manages; C = the people on projects of one's client accounts; O = oneself.
"""

import uuid
from collections.abc import Callable
from typing import Any

from django.db.models import Q, QuerySet

from contexts.crm.application.companies import managed_companies
from contexts.delivery.application import facts as delivery
from contexts.iam.policy import Actor, register_scope
from contexts.org.application.queries import coverage, members_of

from .infrastructure.models import AgreementMonth, Burn, PersonWeek, ProjectMonth

COST_READ = "finance.cost:read"
PROJECTS_READ = "delivery.projects:read"
CONTRACTS_READ = "commercial.contracts:read"
SCHEDULE_READ = "resourcing.schedule:read"
COST_CLASS = "COST"


def _project_ids(actor: Actor, scope: str) -> QuerySet[Any, uuid.UUID]:
    if scope == "P":
        return delivery.managed_projects(actor.membership_id)
    if scope == "C":
        return delivery.client_projects(actor.membership_id)
    return delivery.unit_projects(coverage(actor, scope).unit_ids)


def _project_rule(scope: str) -> Callable[[Actor], Q]:
    return lambda actor: Q(project_id__in=_project_ids(actor, scope))


def _agreement_rule(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        if scope == "C":
            return Q(company_id__in=managed_companies(actor.membership_id))
        if scope == "P":
            return Q(agreement_id__in=delivery.managed_agreements(actor.membership_id))
        return Q(pk__in=[])  # fees of no project are seen at the client level: A or C

    return rule


def _burn_rule(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        if scope == "O":
            return Q(pk__in=[])
        retainers = (
            Q(company_id__in=managed_companies(actor.membership_id))
            if scope == "C"
            else Q(subject_id__in=delivery.managed_agreements(actor.membership_id))
            if scope == "P"
            else Q(pk__in=[])
        )
        return Q(kind="project", subject_id__in=_project_ids(actor, scope)) | Q(kind="retainer") & retainers

    return rule


def _people_rule(scope: str) -> Callable[[Actor], Q]:
    def rule(actor: Actor) -> Q:
        if scope == "O":
            return Q(membership_id=actor.membership_id)
        if scope in ("T", "D"):
            return Q(membership_id__in=members_of(coverage(actor, scope).unit_ids))
        projects = (delivery.managed_projects if scope == "P" else delivery.client_projects)(actor.membership_id)
        return Q(membership_id__in=delivery.team_of(projects))

    return rule


for _scope in ("P", "C", "T", "D"):
    register_scope(ProjectMonth, _scope, _project_rule(_scope))
    register_scope(AgreementMonth, _scope, _agreement_rule(_scope))
for _scope in ("O", "P", "C", "T", "D"):
    register_scope(Burn, _scope, _burn_rule(_scope))
    register_scope(PersonWeek, _scope, _people_rule(_scope))
