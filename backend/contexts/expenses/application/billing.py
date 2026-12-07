"""Approved expenses that clients pay back, for invoicing: what can be billed, and marking it as billed (N-10)."""

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date

from ..infrastructure.models import Expense


@dataclass(frozen=True)
class BillableExpense:
    id: uuid.UUID
    project_id: uuid.UUID
    description: str
    spent_on: date
    currency: str
    amount_minor: int
    approved: bool


def to_bill(project_ids: Iterable[uuid.UUID], through: date) -> list[BillableExpense]:
    """Not billed yet. Those still waiting for a decision are marked, so the run can say so."""
    rows = Expense.objects.filter(project_id__in=set(project_ids), rebill=True, billed_ref__isnull=True,
                                  status__in=("submitted", "approved"), spent_on__lte=through)  # fmt: skip
    return [
        BillableExpense(
            e.id, e.project_id, e.description, e.spent_on, e.currency, e.amount_minor, e.status == "approved"
        )
        for e in rows.order_by("spent_on", "id")
        if e.project_id
    ]


def mark_billed(expense_ids: Collection[uuid.UUID], ref: uuid.UUID) -> bool:
    rows = Expense.objects.filter(id__in=expense_ids, status="approved", billed_ref__isnull=True)
    return rows.update(billed_ref=ref) == len(expense_ids)


def release(refs: Iterable[uuid.UUID]) -> None:
    Expense.objects.filter(billed_ref__in=set(refs)).update(billed_ref=None)
