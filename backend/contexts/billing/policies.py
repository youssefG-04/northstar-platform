"""Who sees which invoices (USER_ROLES section 6: finance A; account managers their clients; project managers the
agreements behind their projects)."""

from django.db.models import Q

from contexts.delivery.application import facts as delivery
from contexts.iam.policy import Actor, register_scope

from .infrastructure.models import Invoice, Payment

READ = "finance.invoices:read"
DRAFT = "finance.invoices:draft"
ISSUE = "finance.invoices:issue"
CREDIT = "finance.invoices:credit_note"
PAYMENTS = "finance.payments:manage"
PAYMENTS_READ = "finance.payments:read"


def _account(actor: Actor) -> Q:
    return Q(company__account_manager_id=actor.membership_id)


def _managed(actor: Actor) -> Q:
    return Q(agreement_id__in=delivery.managed_agreements(actor.membership_id))


register_scope(Invoice, "C", _account)
register_scope(Payment, "C", _account)
register_scope(Invoice, "P", _managed)
