"""Shared scope rules for records that carry `owner_id` and `owning_unit_id` (ADR-0029). Every module with such
records (CRM, commercial, ...) registers these, so the hierarchy means the same thing everywhere."""

from django.db.models import Q

from contexts.iam.policy import Actor

from .queries import coverage


def own(actor: Actor) -> Q:
    return Q(owner_id=actor.membership_id)


def team(actor: Actor) -> Q:
    """T: own records, and records owned within the subtree of units the actor leads or deputizes."""
    return own(actor) | Q(owning_unit_id__in=coverage(actor, "T").unit_ids)


def department(actor: Actor) -> Q:
    """D: as T, plus unassigned records (owning unit outside every sales unit) for leaders of a sales department."""
    cov = coverage(actor, "D")
    query = own(actor) | Q(owning_unit_id__in=cov.unit_ids)
    if cov.unassigned:
        query |= Q(owning_unit__isnull=True) | ~Q(owning_unit_id__in=cov.sales_unit_ids)
    return query


def people(actor: Actor, scope: str, field: str = "membership_id") -> Q:
    """For records about a person (profiles, skills): O = the actor; T and D = the actor and everyone whose current
    home unit is in the subtree of a unit they lead or deputize (S1.1). Unplaced people are reached only by A."""
    from .queries import members_of

    query = Q(**{field: actor.membership_id})
    if scope in ("T", "D"):
        query |= Q(**{f"{field}__in": members_of(coverage(actor, scope).unit_ids)})
    return query
