"""Credit notes (N-9): the only way to correct an issued invoice (L-13, SOD-5). Never more than what is still owed.

Crediting a whole invoice can also put its work back to be billed: the next invoice run then drafts it again."""

import uuid
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Sum

from contexts.finance.application import fx
from contexts.finance.application import setup as finance
from contexts.iam.policy import Actor
from kernel import audit, outbox
from kernel.problems import Problem

from ..domain.lines import Amounts, part_of
from ..infrastructure.models import CreditLine, CreditNote
from ..policies import CREDIT
from . import einvoices
from .balances import settled
from .invoices import InvoiceView, _locked, _release, _touch, get_invoice, invalid, own_day

SERIES = "CN"


def _limit(field: str) -> Problem:
    return Problem("validation.invalid", "A credit note never exceeds what is still owed.",
                   errors=[{"field": field, "code": "above_remaining"}], extra={"rule": "N-9"})  # fmt: skip


@transaction.atomic
def credit(
    actor: Actor, invoice_id: uuid.UUID, *, reason: str, lines: Sequence[Mapping[str, Any]] | None, bill_again: bool,
    day: date | None, lock: int | None,
) -> InvoiceView:  # fmt: skip
    """`lines`: the amounts to take back, including tax (None: everything)."""
    invoice = _locked(actor, CREDIT, invoice_id, lock)
    if invoice.status != "issued":
        raise Problem("state.invalid_transition", "Only an issued invoice can be credited. Edit the draft instead.")
    if not reason.strip():
        raise invalid(("reason", "required"))
    issue_date = own_day(day)
    left: dict[uuid.UUID, Amounts] = {}
    invoice_lines = {li.id: li for li in invoice.lines.order_by("position", "id")}
    given = {
        key: values
        for key, *values in CreditLine.objects.filter(invoice_line__in=invoice_lines)
        .order_by().values_list("invoice_line_id").annotate(Sum("net_minor"), Sum("tax_minor"), Sum("total_minor"))
    }  # fmt: skip
    for key, li in invoice_lines.items():
        net, tax, total = given.get(key, (0, 0, 0))
        left[key] = Amounts(li.net_minor - net, li.tax_minor - tax, li.total_minor - total)
    wanted = {k: a.total_minor for k, a in left.items()}
    if lines is not None:
        wanted = {w["line_id"]: int(w["amount_minor"]) for w in lines}
        if len(wanted) != len(lines) or not wanted.keys() <= left.keys():
            raise invalid(("lines", "unknown_line"))
        for n, (key, amount) in enumerate(wanted.items()):
            if not 0 <= amount <= left[key].total_minor:
                raise _limit(f"lines[{n}].amount_minor")
    parts = {k: part_of(left[k], amount, invoice_lines[k].tax_bp) for k, amount in wanted.items() if amount}
    total = sum(p.total_minor for p in parts.values())
    if not total:
        raise invalid(("lines", "required"))
    before = settled([invoice.id])[invoice.id]
    if total > invoice.total_minor - before.total:
        raise _limit("lines")
    if bill_again and total != invoice.total_minor:
        raise invalid(("bill_again", "whole_invoice_only"))
    note = CreditNote(
        invoice=invoice, issue_date=issue_date, reason=reason.strip(), bill_again=bill_again,
        net_minor=sum(p.net_minor for p in parts.values()), tax_minor=sum(p.tax_minor for p in parts.values()),
        total_minor=total, created_by_id=actor.membership_id,
        base_total_minor=fx.convert(total, invoice.currency, invoice.base_currency, invoice.fx_rate or Decimal(1)),
        number=finance.next_number(invoice.legal_entity_id, SERIES, issue_date),
    )  # fmt: skip
    note.save(force_insert=True)
    CreditLine.objects.bulk_create([CreditLine(
        credit_note=note, invoice_line_id=k, net_minor=p.net_minor, tax_minor=p.tax_minor, total_minor=p.total_minor,
    ) for k, p in parts.items()])  # fmt: skip
    if bill_again:
        _release(li.source_ref for li in invoice_lines.values())
    einvoices.register_credits(invoice)
    _touch(invoice)
    audit.record("billing.credit_note.issued", "invoice", invoice.id,
                 {"number": note.number, "total_minor": total, "reason": note.reason, "bill_again": bill_again},
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("billing.credit_note_issued", {"credit_note_id": str(note.id), "invoice_id": str(invoice.id)})
    return get_invoice(actor, invoice.id)
