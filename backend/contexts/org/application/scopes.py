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
