"""What is still owed on issued invoices: their total, less payments allocated to them and credit notes. It is always
calculated, so an issued invoice itself never changes (L-13)."""

import uuid
from collections.abc import Iterable
from typing import Any, NamedTuple

from django.db.models import F, OuterRef, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce

from ..infrastructure.models import Allocation, CreditNote, Invoice


class Settled(NamedTuple):
    paid_minor: int = 0
    credited_minor: int = 0

    @property
    def total(self) -> int:
        return self.paid_minor + self.credited_minor


def settled(invoice_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Settled]:
    ids = list(invoice_ids)

    def sums(model: Any, amount: str) -> dict[uuid.UUID, int]:
        rows = model.objects.filter(invoice_id__in=ids).order_by().values_list("invoice_id")
        return dict(rows.annotate(Sum(amount)))

    paid, credited = sums(Allocation, "amount_minor"), sums(CreditNote, "total_minor")
    return {i: Settled(paid.get(i, 0), credited.get(i, 0)) for i in ids}


def with_owed(invoices: QuerySet[Invoice]) -> QuerySet[Any]:
    """Issued invoices, each with `owed`."""

    def total(model: Any, amount: str) -> Any:
        rows = model.objects.filter(invoice=OuterRef("pk")).order_by().values("invoice")
        return Coalesce(Subquery(rows.annotate(x=Sum(amount)).values("x")), 0)

    return invoices.filter(status="issued").annotate(
        owed=F("total_minor") - total(Allocation, "amount_minor") - total(CreditNote, "total_minor")
    )
