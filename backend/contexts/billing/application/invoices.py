"""Invoices (FR-FIN-01, FR-FIN-03, FR-FIN-07; S-50, S-52).

- A draft bills one approved agreement in its currency. Lines that come from work (schedule, retainer, time) keep their
  quantity and price; their wording and tax code can change. Other lines need a reason.
- Issuing gives the number (N-5, gap-free), fixes tax rates (N-6), the exchange rate (N-7) and both parties' details.
  From then on the invoice never changes (L-13).
- SOD-5: above the organization's threshold, whoever last set the amounts needs a second person to issue or approve it.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import QuerySet

from contexts.approvals.application import engine as approvals
from contexts.commercial.application import billing as commercial
from contexts.expenses.application import billing as expenses
from contexts.finance.application import fx
from contexts.finance.application import setup as finance
from contexts.iam import directory
from contexts.iam.policy import Actor, can, scope_filter, sod_violation
from contexts.resourcing.application import billing as resourcing
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.lines import Amounts, LineError, before_tax, including_tax
from ..infrastructure.models import Allocation, BillingSettings, CreditNote, Invoice, InvoiceLine
from ..policies import CREDIT, DRAFT, ISSUE, PAYMENTS, PAYMENTS_READ, READ
from . import einvoices
from .balances import Settled, settled, with_owed

REQUEST_TYPE = "invoice"
SERIES = "INV"
MAX_LINES = 500


def invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


def _state(detail: str) -> Problem:
    return Problem("state.invalid_transition", detail)


# settings ---------------------------------------------------------------------------------------------------------


def threshold() -> int | None:
    return BillingSettings.objects.values_list("approval_threshold_minor", flat=True).first()


def set_threshold(actor: Actor, value: int | None) -> int | None:
    if value is not None and value < 0:
        raise invalid(("approval_threshold_minor", "invalid"))
    BillingSettings.objects.update_or_create(defaults={"approval_threshold_minor": value})
    audit.record("billing.settings.updated", "billing_settings", "billing", {"approval_threshold_minor": value},
                 actor_id=actor.identity_id)  # fmt: skip
    return value


# views ------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class InvoiceLineView:
    id: uuid.UUID
    kind: str
    project_id: uuid.UUID | None
    project_name: str
    period_start: date | None
    period_end: date | None
    reason: str
    description_en: str
    description_ar: str
    unit: str
    quantity: Decimal
    unit_price_minor: int
    tax_included: bool
    tax_code_id: uuid.UUID | None
    tax_bp: int
    net_minor: int
    tax_minor: int
    total_minor: int


@dataclass(frozen=True)
class InvoiceRow:
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    number: str
    status: str
    run_id: uuid.UUID | None
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    agreement_id: uuid.UUID
    agreement_number: str
    agreement_name: str
    currency: str
    total_minor: int
    paid_minor: int
    credited_minor: int
    owed_minor: int  # issued invoices only
    issue_date: date | None
    due_date: date | None
    days_late: int  # still owed after the due date
    issues: list[str]  # what stops a draft from being issued
    needs_second_person: bool
    einvoice: str  # where it stands with the tax authority; empty when it needs no registration
    version: int


@dataclass(frozen=True)
class PaidPart:
    payment_id: uuid.UUID
    received_on: date
    reference: str
    amount_minor: int


@dataclass(frozen=True)
class CreditView:
    id: uuid.UUID
    number: str
    issue_date: date
    reason: str
    bill_again: bool
    total_minor: int


@dataclass(frozen=True)
class InvoiceView(InvoiceRow):
    entity_name_en: str
    entity_name_ar: str
    payment_terms_days: int
    net_minor: int
    tax_minor: int
    base_currency: str
    base_total_minor: int | None
    fx_rate: Decimal | None
    fx_source: str
    fx_date: date | None
    edited_by_name: str
    approved_by_name: str
    issued_by_name: str
    sent_to: str
    lines: list[InvoiceLineView]
    approval_id: uuid.UUID | None  # waiting for a decision
    can_edit: bool
    can_issue: bool
    can_request_approval: bool
    payments: list[PaidPart]  # for those who may see payments
    credit_notes: list[CreditView]
    can_credit: bool
    can_pay: bool


@dataclass(frozen=True)
class _Worth:
    """An invoice in its legal entity's currency: frozen once issued, today's rate before that."""

    base_currency: str
    total_minor: int | None  # None: no exchange rate
    rate: Decimal | None
    source: str
    date: date | None


def _worth(invoice: Invoice, on: date, rates: dict[tuple[str, str], fx.FxView | None] | None = None) -> _Worth:
    base = invoice.legal_entity.base_currency
    if invoice.status == "issued":
        return _Worth(invoice.base_currency, invoice.base_total_minor, invoice.fx_rate, invoice.fx_source,
                      invoice.fx_date)  # fmt: skip
    if invoice.currency == base:
        return _Worth(base, invoice.total_minor, Decimal(1), "", on)
    pair = (invoice.currency, base)
    if rates is None or pair not in rates:
        found = fx.rate_for(*pair, on)
        if rates is not None:
            rates[pair] = found
    else:
        found = rates[pair]
    if found is None:
        return _Worth(base, None, None, "", None)
    return _Worth(base, fx.convert(invoice.total_minor, *pair, found.rate), found.rate, found.source, found.date)


def _issues(invoice: Invoice, lines: Sequence[InvoiceLine], worth: _Worth, no_client_details: bool) -> list[str]:
    if invoice.status != "draft":
        return []
    out = []
    if not lines:
        out.append("no_lines")
    if any(li.tax_code_id is None for li in lines):
        out.append("missing_tax_code")
    if worth.total_minor is None:
        out.append("no_fx_rate")
    if no_client_details:
        out.append("no_client_details")
    return out


def _second_person(actor: Actor, invoice: Invoice, worth: _Worth, limit: int | None) -> bool:
    """SOD-5: whether someone else must issue or approve this draft."""
    return (
        invoice.status == "draft"
        and limit is not None
        and worth.total_minor is not None
        and worth.total_minor > limit
        and invoice.approved_by_id is None
        and invoice.edited_by_id == actor.membership_id
    )


def _row_values(
    actor: Actor, i: Invoice, lines: Sequence[InvoiceLine], worth: _Worth, limit: int | None, paid: Settled,
    not_ready: Collection[uuid.UUID], einvoice: str,
) -> dict[str, Any]:  # fmt: skip
    owed = i.total_minor - paid.total if i.status == "issued" else 0
    late = (clock.now().date() - i.due_date).days if owed and i.due_date else 0
    return {
        "id": i.id, "legal_entity_id": i.legal_entity_id, "paid_minor": paid.paid_minor,
        "credited_minor": paid.credited_minor, "owed_minor": owed, "days_late": max(late, 0),
        "number": i.number, "status": i.status, "run_id": i.run_id, "company_id": i.company_id,
        "company_name_en": i.company.name_en, "company_name_ar": i.company.name_ar, "agreement_id": i.agreement_id,
        "agreement_number": i.agreement.number, "agreement_name": i.agreement.name, "currency": i.currency,
        "total_minor": i.total_minor, "issue_date": i.issue_date, "due_date": i.due_date,
        "issues": _issues(i, lines, worth, i.id in not_ready),
        "einvoice": einvoice, "needs_second_person": _second_person(actor, i, worth, limit),
        "version": i.version,
    }  # fmt: skip


def _readable(actor: Actor) -> QuerySet[Invoice]:
    return Invoice.objects.filter(scope_filter(actor, READ, Invoice)).select_related(
        "company", "agreement", "legal_entity"
    )


def rows_of(actor: Actor, invoices: Iterable[Invoice]) -> list[InvoiceRow]:
    found = list(invoices)
    lines: dict[uuid.UUID, list[InvoiceLine]] = {}
    for line in InvoiceLine.objects.filter(invoice__in=[i for i in found if i.status == "draft"]):
        lines.setdefault(line.invoice_id, []).append(line)
    today, limit = clock.now().date(), threshold()
    rates: dict[tuple[str, str], fx.FxView | None] = {}
    paid = settled(i.id for i in found)
    not_ready, registered = einvoices.not_ready(found), einvoices.status_of([i.id for i in found])
    return [
        InvoiceRow(
            **_row_values(
                actor,
                i,
                lines.get(i.id, []),
                _worth(i, today, rates),
                limit,
                paid[i.id],
                not_ready,
                registered.get(i.id, ""),
            )
        )
        for i in found
    ]


def list_invoices(
    actor: Actor, *, status: str = "", run_id: uuid.UUID | None = None, company_id: uuid.UUID | None = None
) -> list[InvoiceRow]:
    rows = _readable(actor)
    if status in ("unpaid", "late", "paid"):  # issued invoices, by what is still owed
        rows = with_owed(rows).filter(**{"owed__gt" if status != "paid" else "owed": 0})
        if status == "late":
            rows = rows.filter(due_date__lt=clock.now().date())
        status = ""
    for name, value in (("status", status), ("run_id", run_id), ("company_id", company_id)):
        if value:
            rows = rows.filter(**{name: value})
    return rows_of(actor, rows.order_by("-created_at", "-id")[:500])


def _view(actor: Actor, invoice: Invoice) -> InvoiceView:
    i = invoice
    lines = list(i.lines.select_related("project").order_by("position", "id"))
    worth, limit = _worth(i, clock.now().date()), threshold()
    people = directory.members([i.edited_by_id, i.approved_by_id, i.issued_by_id])

    def name(membership_id: uuid.UUID | None) -> str:
        return people[membership_id].name if membership_id in people else ""

    base = _row_values(actor, i, lines, worth, limit, settled([i.id])[i.id], einvoices.not_ready([i]),
                       einvoices.status_of([i.id]).get(i.id, ""))  # fmt: skip
    owed = base["owed_minor"] > 0
    paid = Allocation.objects.filter(invoice=i).select_related("payment").order_by("payment__received_on", "id")
    pending = next((r.id for r in approvals.history(REQUEST_TYPE, i.id) if r.status == "pending"), None)
    draft = i.status == "draft"
    return InvoiceView(
        **base, entity_name_en=i.legal_entity.name_en,
        entity_name_ar=i.legal_entity.name_ar, payment_terms_days=i.payment_terms_days, net_minor=i.net_minor,
        tax_minor=i.tax_minor, base_currency=worth.base_currency, base_total_minor=worth.total_minor,
        fx_rate=worth.rate.normalize() if worth.rate else None, fx_source=worth.source, fx_date=worth.date,
        edited_by_name=name(i.edited_by_id), approved_by_name=name(i.approved_by_id),
        issued_by_name=name(i.issued_by_id), sent_to=i.sent_to,
        lines=[InvoiceLineView(
            li.id, li.kind, li.project_id, li.project.name if li.project else "", li.period_start, li.period_end,
            li.reason, li.description_en, li.description_ar, li.unit, li.quantity.normalize(), li.unit_price_minor,
            li.tax_included, li.tax_code_id, li.tax_bp, li.net_minor, li.tax_minor, li.total_minor,
        ) for li in lines],
        approval_id=pending, can_edit=draft and can(actor, DRAFT, i), can_issue=draft and can(actor, ISSUE, i),
        can_request_approval=draft and pending is None and base["needs_second_person"] and can(actor, DRAFT, i),
        payments=[PaidPart(a.payment_id, a.payment.received_on, a.payment.reference, a.amount_minor) for a in paid]
        if can(actor, PAYMENTS_READ) else [],
        credit_notes=[CreditView(c.id, c.number, c.issue_date, c.reason, c.bill_again, c.total_minor)
                      for c in CreditNote.objects.filter(invoice=i).order_by("created_at", "id")],
        can_credit=owed and can(actor, CREDIT, i), can_pay=owed and can(actor, PAYMENTS),
    )  # fmt: skip


def get_invoice(actor: Actor, invoice_id: uuid.UUID) -> InvoiceView:
    invoice = _readable(actor).filter(id=invoice_id).first()
    if invoice is None:
        raise Problem("not_found")
    return _view(actor, invoice)


def _locked(actor: Actor, permission: str, invoice_id: uuid.UUID, lock: int | None) -> Invoice:
    rows = Invoice.objects.filter(scope_filter(actor, permission, Invoice), id=invoice_id)
    invoice = rows.select_for_update(of=("self",)).select_related("legal_entity").first()
    if invoice is None:
        raise Problem("not_found")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != invoice.version:
        raise Problem("conflict.version_mismatch")
    return invoice


def _editable(actor: Actor, invoice_id: uuid.UUID, lock: int | None) -> Invoice:
    invoice = _locked(actor, DRAFT, invoice_id, lock)
    if invoice.status == "issued":
        raise Problem("state.invalid_transition", "An issued invoice never changes. Create a credit note instead.",
                      extra={"rule": "L-13"})  # fmt: skip
    if invoice.status != "draft":
        raise _state("This draft was discarded.")
    return invoice


# lines ------------------------------------------------------------------------------------------------------------


class TaxRates:
    """Tax rates of one legal entity on one day, each looked up once."""

    def __init__(self, legal_entity_id: uuid.UUID, on: date) -> None:
        self.entity, self.on = legal_entity_id, on
        self._found: dict[uuid.UUID, int | None] = {}

    def find(self, tax_code_id: uuid.UUID) -> int | None:
        if tax_code_id not in self._found:
            try:
                self._found[tax_code_id] = finance.tax_rate(tax_code_id, self.entity, self.on)
            except Problem:
                self._found[tax_code_id] = None
        return self._found[tax_code_id]


def price(line: InvoiceLine, tax_bp: int) -> None:
    amounts: Amounts = (
        including_tax(line.unit_price_minor, tax_bp)
        if line.tax_included
        else before_tax(line.quantity, line.unit_price_minor, tax_bp)
    )
    line.tax_bp = tax_bp
    line.net_minor, line.tax_minor, line.total_minor = amounts.net_minor, amounts.tax_minor, amounts.total_minor


def sum_up(invoice: Invoice, lines: Iterable[InvoiceLine]) -> None:
    found = list(lines)
    invoice.net_minor = sum(li.net_minor for li in found)
    invoice.tax_minor = sum(li.tax_minor for li in found)
    invoice.total_minor = sum(li.total_minor for li in found)


def _release(refs: Iterable[uuid.UUID | None]) -> None:
    wanted = {r for r in refs if r}
    if wanted:
        commercial.release(wanted)
        resourcing.release(wanted)
        expenses.release(wanted)


def create(actor: Actor, agreement_id: uuid.UUID) -> InvoiceView:
    """An empty draft for an approved agreement (L-13: same client and currency)."""
    found = commercial.billable_agreements([agreement_id])
    if not found:
        raise invalid(("agreement_id", "agreement_not_approved"))
    a = found[0]
    invoice = Invoice(legal_entity_id=a.legal_entity_id, company_id=a.company_id, agreement_id=a.id,
                      currency=a.currency, payment_terms_days=a.payment_terms_days, edited_by_id=actor.membership_id,
                      created_by_id=actor.membership_id)  # fmt: skip
    invoice.save(force_insert=True)
    audit.record("billing.invoice.drafted", "invoice", invoice.id, {"agreement_id": str(a.id)},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_invoice(actor, invoice.id)


def _edited_line(raw: Mapping[str, Any], existing: InvoiceLine | None, i: int, rates: TaxRates) -> InvoiceLine:
    line = existing or InvoiceLine(kind="manual")
    line.position = i
    for name in ("description_en", "description_ar"):
        setattr(line, name, str(raw.get(name) or "").strip()[:500])
    errors = []
    if not (line.description_en or line.description_ar):
        errors.append((f"lines[{i}].description_en", "required"))
    if line.kind == "manual":
        line.reason = str(raw.get("reason") or "").strip()[:300]
        line.unit = str(raw.get("unit") or "item")
        line.quantity, line.unit_price_minor = Decimal(raw.get("quantity") or 0), int(raw.get("unit_price_minor") or 0)
        if not line.reason:
            errors.append((f"lines[{i}].reason", "required"))
    line.tax_code_id = raw.get("tax_code_id")
    tax_bp = rates.find(line.tax_code_id) if line.tax_code_id else 0
    if tax_bp is None:
        errors.append((f"lines[{i}].tax_code_id", "invalid_tax_code"))
    try:
        price(line, tax_bp or 0)
    except LineError as exc:
        errors.append((f"lines[{i}].{exc.field}", str(exc)))
    if errors:
        raise invalid(*errors)
    return line


@transaction.atomic
def update(actor: Actor, invoice_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None) -> InvoiceView:
    """Set a draft's lines (the whole list) and payment terms. A line left out frees what it billed for a later run."""
    invoice = _editable(actor, invoice_id, lock)
    if data.get("payment_terms_days") is not None:
        invoice.payment_terms_days = int(data["payment_terms_days"])
    if data.get("lines") is not None:
        existing = {li.id: li for li in invoice.lines.all()}
        wanted = [raw.get("id") for raw in data["lines"] if raw.get("id")]
        if len(set(wanted)) != len(wanted) or not set(wanted) <= existing.keys():
            raise invalid(("lines", "unknown_line"))
        rates = TaxRates(invoice.legal_entity_id, clock.now().date())
        kept = [
            _edited_line(raw, existing.get(raw["id"]) if raw.get("id") else None, i, rates)
            for i, raw in enumerate(data["lines"])
        ]
        removed = [li for key, li in existing.items() if key not in wanted]
        # Parts of one billed item (one per tax code) stay or go together.
        if {li.source_ref for li in removed if li.source_ref} & {li.source_ref for li in kept if li.source_ref}:
            raise invalid(("lines", "remove_together"))
        _release(li.source_ref for li in removed)
        InvoiceLine.objects.filter(id__in=[li.id for li in removed]).delete()
        for line in kept:
            line.invoice = invoice
            line.save()
        sum_up(invoice, kept)
        invoice.edited_by_id = actor.membership_id
        invoice.approved_by = None
        approvals.cancel(REQUEST_TYPE, invoice.id)
    _touch(invoice)
    audit.record("billing.invoice.edited", "invoice", invoice.id, {"total_minor": invoice.total_minor},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_invoice(actor, invoice.id)


def _touch(invoice: Invoice) -> None:
    invoice.version += 1
    invoice.updated_at = clock.now()
    invoice.save()


@transaction.atomic
def void_draft(actor: Actor, invoice_id: uuid.UUID, *, lock: int | None) -> InvoiceView:
    """Discard a draft; what it billed can be billed again."""
    invoice = _editable(actor, invoice_id, lock)
    _release(invoice.lines.values_list("source_ref", flat=True))
    invoice.lines.update(period_key="")
    approvals.cancel(REQUEST_TYPE, invoice.id)
    invoice.status = "void"
    _touch(invoice)
    audit.record("billing.invoice.voided", "invoice", invoice.id, {}, actor_id=actor.identity_id)
    return get_invoice(actor, invoice.id)


# approval and issuing (SOD-5, L-13, N-5, N-6, N-7) ----------------------------------------------------------------


@transaction.atomic
def request_approval(actor: Actor, invoice_id: uuid.UUID, *, lock: int | None) -> InvoiceView:
    invoice = _editable(actor, invoice_id, lock)
    worth = _worth(invoice, clock.now().date())
    if not _second_person(actor, invoice, worth, threshold()):
        raise _state("This invoice needs no approval from someone else.")
    _touch(invoice)
    company = invoice.company
    label = f"{invoice.agreement.number} · {invoice.total_minor / 10 ** fx.minor_digits(invoice.currency):,.2f}"
    approvals.submit(
        REQUEST_TYPE, invoice.id, version=invoice.version, requester=actor.membership_id,
        summary=f"{company.name_en or company.name_ar}: {label} {invoice.currency}",
        summary_ar=f"{company.name_ar or company.name_en}: {label} {invoice.currency}",
        attributes={"base_total_minor": worth.total_minor or 0}, excluded=[invoice.edited_by_id],
    )  # fmt: skip
    return get_invoice(actor, invoice.id)


def on_decided(actor: Actor, invoice_id: uuid.UUID, decision: str, comment: str) -> None:
    invoice = Invoice.objects.select_for_update().get(id=invoice_id)
    if decision == "approve" and invoice.status == "draft":
        invoice.approved_by_id = actor.membership_id
        _touch(invoice)
    audit.record(f"billing.invoice.approval_{decision}", "invoice", invoice.id, {"comment": comment},
                 actor_id=actor.identity_id)  # fmt: skip


def _parties(invoice: Invoice) -> dict[str, dict[str, str]]:
    entity, company = invoice.legal_entity, invoice.company
    return {
        "seller": {"name_en": entity.name_en, "name_ar": entity.name_ar, "address": entity.address,
                   "tax_id": entity.tax_registration, "country": entity.country},
        "buyer": {"name_en": company.name_en, "name_ar": company.name_ar, "tax_id": company.tax_id},
    }  # fmt: skip


def own_day(day: date | None) -> date:
    """The date on the person's own calendar: a day either side of the server's."""
    now = clock.now().date()
    if day and abs((day - now).days) > 1:
        raise invalid(("today", "invalid_date"))
    return day or now


@transaction.atomic
def issue(actor: Actor, invoice_id: uuid.UUID, *, day: date | None, lock: int | None) -> InvoiceView:
    invoice = _locked(actor, ISSUE, invoice_id, lock)
    if invoice.status != "draft":
        raise _state("This invoice was already issued." if invoice.status == "issued" else "This draft was discarded.")
    issue_date = own_day(day)
    lines = list(invoice.lines.order_by("position", "id"))
    rates = TaxRates(invoice.legal_entity_id, issue_date)
    errors = [] if lines else [("lines", "required")]
    for i, line in enumerate(lines):
        tax_bp = rates.find(line.tax_code_id) if line.tax_code_id else None
        if tax_bp is None:
            errors.append((f"lines[{i}].tax_code_id", "required" if not line.tax_code_id else "invalid_tax_code"))
        else:
            price(line, tax_bp)
    if einvoices.not_ready([invoice]):
        errors.append(("company_id", "no_client_details"))
    if errors:
        raise invalid(*errors)
    sum_up(invoice, lines)
    worth = _worth(invoice, issue_date)
    if worth.total_minor is None:
        raise invalid(("currency", "no_fx_rate"))
    if _second_person(actor, invoice, worth, threshold()):
        raise sod_violation("SOD-5", "Someone else must approve or issue an invoice of this size.")
    for line in lines:
        line.save()
    approvals.cancel(REQUEST_TYPE, invoice.id)
    invoice.base_currency, invoice.base_total_minor = worth.base_currency, worth.total_minor
    invoice.fx_rate, invoice.fx_source, invoice.fx_date = worth.rate, worth.source, worth.date
    invoice.parties = _parties(invoice)
    invoice.issue_date, invoice.due_date = issue_date, issue_date + timedelta(days=invoice.payment_terms_days)
    invoice.issued_by_id, invoice.issued_at = actor.membership_id, clock.now()
    invoice.status = "issued"
    invoice.number = finance.next_number(invoice.legal_entity_id, SERIES, issue_date)  # N-5: locked until commit
    _touch(invoice)
    einvoices.register_invoice(invoice)
    audit.record("billing.invoice.issued", "invoice", invoice.id,
                 {"number": invoice.number, "total_minor": invoice.total_minor, "currency": invoice.currency},
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("billing.invoice_issued", {"invoice_id": str(invoice.id), "number": invoice.number})
    return get_invoice(actor, invoice.id)


def may_decide(actor: Actor, permission: str, invoice_id: uuid.UUID) -> bool:
    invoice = Invoice.objects.filter(id=invoice_id).first()
    return invoice is not None and can(actor, permission, invoice)


def version_of(invoice_id: uuid.UUID) -> int | None:
    return Invoice.objects.filter(id=invoice_id).values_list("version", flat=True).first()


def any_issued_from_agreement() -> bool:
    """The onboarding activation checklist (workflow 2.5): a first invoice issued from an agreement."""
    return Invoice.objects.filter(status="issued", agreement_id__isnull=False).exists()
