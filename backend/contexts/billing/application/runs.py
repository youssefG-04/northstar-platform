"""Invoice runs (FR-FIN-02; S-51): one draft per agreement with everything due and not billed yet.

- Fixed fees and instalments: the items of the billing schedule due by the run's date, at their agreed total.
- Retainers: the fee of every period that has begun; overage of finished periods, under the agreement's terms (N-1).
- Time and materials: approved billable time, at the rates kept with it.
- Approved expenses that the client pays back, at the amount spent (N-10).

What was billed is marked at its source, so a second run (even at the same moment) finds nothing to bill twice. What
cannot be billed is reported as an exception with the reason.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction

from contexts.commercial.application import billing as commercial
from contexts.commercial.application import catalogue
from contexts.crm.application import companies as crm
from contexts.delivery.application import facts as delivery
from contexts.expenses.application import billing as expenses
from contexts.finance.application import setup as finance
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.resourcing.application import billing as resourcing
from kernel import audit, clock, ids
from kernel.problems import Problem

from ..domain.lines import half_up, hours, share
from ..domain.periods import Period, periods
from ..domain.retainers import usage
from ..infrastructure.models import Invoice, InvoiceLine, InvoiceRun
from ..policies import READ
from .invoices import InvoiceRow, TaxRates, invalid, price, rows_of, sum_up

KINDS = ("fixed", "tm", "retainer")
MARK = {"schedule": commercial.mark_billed, "time": resourcing.mark_billed, "expense": expenses.mark_billed}
MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_AR = [
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
]  # fmt: skip
ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _span(start: date, end: date) -> tuple[str, str]:
    def one(d: date, months: Sequence[str]) -> str:
        return f"{d.day} {months[d.month - 1]} {d.year}"

    en = [one(d, MONTHS_EN) for d in (start, end)]
    ar = [one(d, MONTHS_AR).translate(ARABIC_DIGITS) for d in (start, end)]
    return f"{en[0]} - {en[1]}", f"{ar[0]} - {ar[1]}"


# views ------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RunException:
    code: str
    agreement_id: uuid.UUID
    agreement_number: str
    agreement_name: str
    company_name_en: str
    company_name_ar: str
    minutes: int
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class RunRow:
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    through: date
    created_at: datetime
    created_by_name: str
    drafts: int
    invoices: int


@dataclass(frozen=True)
class RunView(RunRow):
    exceptions: list[RunException]
    proposals: list[InvoiceRow]


# the run ----------------------------------------------------------------------------------------------------------


@dataclass
class _Draft:
    agreement: commercial.BillableAgreement
    rates: TaxRates
    lines: list[InvoiceLine] = field(default_factory=list)
    marks: list[tuple[str, list[uuid.UUID], uuid.UUID]] = field(default_factory=list)  # (source, ids, mark)

    def tax_code(self) -> uuid.UUID | None:
        """The one tax code everything in the agreement uses; with several, a person chooses on the draft."""
        codes = list(self.agreement.tax_weights)
        return codes[0] if len(codes) == 1 else None

    def add(self, *, tax_code: uuid.UUID | None, tax_included: bool = False, **values: Any) -> None:
        tax_bp = self.rates.find(tax_code) if tax_code else None
        line = InvoiceLine(position=len(self.lines), tax_included=tax_included,
                           tax_code_id=tax_code if tax_bp is not None else None, **values)  # fmt: skip
        price(line, tax_bp or 0)
        self.lines.append(line)


@dataclass
class _Run:
    through: date
    projects: dict[uuid.UUID, tuple[uuid.UUID, str]]
    drafts: list[_Draft] = field(default_factory=list)
    exceptions: list[dict[str, Any]] = field(default_factory=list)

    def report(self, a: commercial.BillableAgreement, code: str, minutes: int = 0, currency: str = "",
               amount_minor: int = 0) -> None:  # fmt: skip
        self.exceptions.append({"code": code, "agreement_id": str(a.id), "minutes": minutes, "currency": currency,
                                "amount_minor": amount_minor})  # fmt: skip


def _schedule(run: _Run, draft: _Draft) -> None:
    codes = list(draft.agreement.tax_weights) or [None]
    weights = [draft.agreement.tax_weights.get(c, 1) for c in codes]
    for item in draft.agreement.items:
        if item.due_date > run.through:
            continue
        ref = ids.uuid7()
        text = item.description or draft.agreement.name
        for code, amount in zip(codes, share(item.amount_minor, weights), strict=True):
            if amount:
                draft.add(kind="schedule", source_ref=ref, tax_code=code, tax_included=True, quantity=Decimal(1),
                          unit_price_minor=amount, description_en=text, description_ar=text)  # fmt: skip
        draft.marks.append(("schedule", [item.id], ref))


@dataclass
class _Periods:
    """The retainer periods already billed. One whose invoice was credited to be billed again is free, under a new key,
    so the database still allows each to be billed once."""

    billed: set[str] = field(default_factory=set)
    rounds: Counter[str] = field(default_factory=Counter)

    def free(self, name: str) -> str | None:
        if name in self.billed:
            return None
        return f"{name}#{self.rounds[name] + 1}" if self.rounds[name] else name


def _retainer(
    run: _Run, draft: _Draft, billed: _Periods, worked: Sequence[resourcing.BillableTime],
    waiting: Sequence[resourcing.BillableTime],
) -> None:  # fmt: skip
    a = draft.agreement
    terms = a.retainer
    if terms is None or (a.end_date is None and a.status in ("ended", "terminated")):
        return
    rows = list(periods(a.start_date, a.end_date, run.through))
    for p in rows:
        if key := billed.free(f"fee:{a.id}:{p.start}"):
            en, ar = _span(p.start, p.end)
            draft.add(kind="retainer", source_ref=ids.uuid7(), period_key=key, period_start=p.start, period_end=p.end,
                      tax_code=draft.tax_code(), quantity=p.portion, unit="month", unit_price_minor=terms.fee_minor,
                      description_en=f"Monthly fee, {en}", description_ar=f"الرسوم الشهرية، {ar}")  # fmt: skip

    def allowance(p: Period) -> Decimal:
        """The hours in force when the period ended (change orders raise them from then on)."""
        in_force = [x.hours for x in terms.allowances if x.since <= p.end]
        return in_force[-1] if in_force else terms.allowances[0].hours

    def spent(p: Period) -> Decimal:
        return Decimal(sum(e.minutes for e in worked if p.start <= e.date <= p.end)) / 60

    finished = [p for p in rows if p.end <= run.through]
    if not any(x.hours for x in terms.allowances) or not finished:
        return
    roll = lambda unused: commercial.rollover(unused, terms.rollover_rule, terms.rollover_cap)  # noqa: E731
    for u in usage(finished, allowance, spent, roll):
        key = billed.free(f"overage:{a.id}:{u.period.start}")
        if not u.over or key is None:
            continue
        if terms.overage_rate_minor is None:
            if u.period is finished[-1]:
                run.report(a, "overage_without_terms", half_up(u.over * 60))  # N-1: a change order bills it, or nobody
            continue
        if any(e.date <= u.period.end for e in waiting):
            continue  # reported as unapproved time; the overage follows once it is decided
        ref = ids.uuid7()
        en, ar = _span(u.period.start, u.period.end)
        draft.add(kind="overage", source_ref=ref, period_key=key, period_start=u.period.start,
                  period_end=u.period.end, tax_code=draft.tax_code(), quantity=hours(half_up(u.over * 60)), unit="hour",
                  unit_price_minor=terms.overage_rate_minor, description_en=f"Hours above the allowance, {en}",
                  description_ar=f"ساعات فوق الرصيد المتفق عليه، {ar}")  # fmt: skip
        entries = [e.id for e in worked if u.period.start <= e.date <= u.period.end]
        draft.marks.append(("time", entries, ref))


def _time(run: _Run, draft: _Draft, entries: Sequence[resourcing.BillableTime], roles: dict[uuid.UUID, Any]) -> None:
    a = draft.agreement
    groups: dict[tuple[uuid.UUID, uuid.UUID | None, int], list[resourcing.BillableTime]] = defaultdict(list)
    unpriced = 0
    foreign: dict[str, int] = defaultdict(int)
    for e in entries:
        if e.rate_minor is None:
            unpriced += e.minutes
        elif e.currency != a.currency:
            foreign[e.currency] += e.minutes
        else:
            groups[(e.project_id, e.job_role_id, e.rate_minor)].append(e)
    if unpriced:
        run.report(a, "time_without_rate", unpriced)
    for currency, minutes in foreign.items():
        run.report(a, "currency_mismatch", minutes, currency)
    for (project_id, role_id, rate), rows in groups.items():
        ref = ids.uuid7()
        start, end = min(e.date for e in rows), max(e.date for e in rows)
        (en, ar), role = _span(start, end), roles.get(role_id) if role_id else None
        project = run.projects[project_id][1]
        work_en = (role.name_en or role.name_ar) if role else "Time"
        work_ar = (role.name_ar or role.name_en) if role else "ساعات عمل"
        draft.add(kind="time", source_ref=ref, project_id=project_id, period_start=start, period_end=end,
                  tax_code=draft.tax_code(), quantity=hours(sum(e.minutes for e in rows)), unit="hour",
                  unit_price_minor=rate, description_en=f"{project}: {work_en}, {en}"[:500],
                  description_ar=f"{project}: {work_ar}، {ar}"[:500])  # fmt: skip
        draft.marks.append(("time", [e.id for e in rows], ref))


def _expenses(run: _Run, draft: _Draft, rows: Sequence[expenses.BillableExpense]) -> None:
    a = draft.agreement
    waiting: dict[tuple[str, str], int] = defaultdict(int)
    for e in rows:
        if not e.approved:
            waiting[("unapproved_expense", e.currency)] += e.amount_minor
        elif e.currency != a.currency:
            waiting[("expense_currency", e.currency)] += e.amount_minor
        else:
            ref = ids.uuid7()
            en, ar = _span(e.spent_on, e.spent_on)
            draft.add(kind="expense", source_ref=ref, project_id=e.project_id, period_start=e.spent_on,
                      period_end=e.spent_on, tax_code=draft.tax_code(), quantity=Decimal(1), unit="item",
                      unit_price_minor=e.amount_minor, description_en=f"{e.description}, {en.split(' - ')[0]}",
                      description_ar=f"{e.description}، {ar.split(' - ')[0]}")  # fmt: skip
            draft.marks.append(("expense", [e.id], ref))
    for (code, currency), amount in waiting.items():
        run.report(a, code, currency=currency, amount_minor=amount)


def _billed_periods(agreement_ids: Collection[uuid.UUID]) -> _Periods:
    rows = InvoiceLine.objects.filter(invoice__agreement_id__in=agreement_ids).exclude(period_key="")
    out = _Periods()
    for key, again in rows.values_list("period_key", "invoice__credit_notes__bill_again"):
        name = key.partition("#")[0]
        out.rounds[name] += 1
        if not again:
            out.billed.add(name)
    return out


def _propose(entity_id: uuid.UUID, through: date, kinds: Collection[str], company_ids: Collection[uuid.UUID]) -> _Run:
    wanted = commercial.billable_ids(entity_id, kinds, company_ids)
    commercial.lock_agreements(wanted)
    agreements = commercial.billable_agreements(wanted)
    projects = delivery.agreement_projects([a.id for a in agreements])
    run = _Run(through, projects)
    by_kind: dict[str, set[uuid.UUID]] = defaultdict(set)
    kind_of = {a.id: a.kind for a in agreements}
    for project, (agreement_id, _) in projects.items():
        by_kind[kind_of[agreement_id]].add(project)

    def grouped[T: (resourcing.BillableTime, expenses.BillableExpense)](rows: Sequence[T]) -> dict[uuid.UUID, list[T]]:
        out: dict[uuid.UUID, list[T]] = defaultdict(list)
        for e in rows:
            out[projects[e.project_id][0]].append(e)
        return out

    time = grouped(resourcing.approved_time(by_kind["tm"], through))
    worked = grouped(resourcing.worked_time(by_kind["retainer"], through))
    waiting = grouped(resourcing.waiting_time(by_kind["tm"] | by_kind["retainer"], through))
    spent = grouped(expenses.to_bill(projects, through))
    billed = _billed_periods([a.id for a in agreements])
    roles = {r.id: r for r in catalogue.list_job_roles()}
    rates = TaxRates(entity_id, clock.now().date())
    for a in agreements:
        draft = _Draft(a, rates)
        _schedule(run, draft)
        _retainer(run, draft, billed, worked[a.id], waiting[a.id])
        _time(run, draft, time[a.id], roles)
        _expenses(run, draft, spent[a.id])
        if waiting[a.id]:
            run.report(a, "unapproved_time", sum(e.minutes for e in waiting[a.id]))
        if draft.lines:
            run.drafts.append(draft)
            if a.status in ("ended", "terminated"):
                run.report(a, "closed_agreement")
    return run


def start(
    actor: Actor, *, legal_entity_id: uuid.UUID | None, through: date, kinds: Collection[str],
    company_ids: Collection[uuid.UUID],
) -> RunView:  # fmt: skip
    entity = finance.active_entity(legal_entity_id)
    if not set(kinds) <= set(KINDS):
        raise invalid(("kinds", "invalid_choice"))
    if abs((through - clock.now().date()).days) > 366:
        raise invalid(("through", "invalid_date"))
    try:
        with transaction.atomic():
            row = _save(actor, entity.id, through, kinds, company_ids)
    except IntegrityError:
        raise _raced() from None
    return get_run(actor, row.id)


def _raced() -> Problem:
    return Problem("conflict.version_mismatch", "Something in this run was billed or changed meanwhile. Run it again.")


def _save(
    actor: Actor, entity_id: uuid.UUID, through: date, kinds: Collection[str], company_ids: Collection[uuid.UUID]
) -> InvoiceRun:
    found = _propose(entity_id, through, kinds, company_ids)
    row = InvoiceRun(legal_entity_id=entity_id, through=through, kinds=sorted(kinds),
                     company_ids=[str(c) for c in company_ids], exceptions=found.exceptions,
                     created_by_id=actor.membership_id)  # fmt: skip
    row.save(force_insert=True)
    invoices, lines = [], []
    for draft in found.drafts:
        a = draft.agreement
        invoice = Invoice(run=row, legal_entity_id=entity_id, company_id=a.company_id, agreement_id=a.id,
                          currency=a.currency, payment_terms_days=a.payment_terms_days,
                          edited_by_id=actor.membership_id, created_by_id=actor.membership_id)  # fmt: skip
        sum_up(invoice, draft.lines)
        for line in draft.lines:
            line.invoice = invoice
        invoices.append(invoice)
        lines.extend(draft.lines)
    Invoice.objects.bulk_create(invoices)
    InvoiceLine.objects.bulk_create(lines)
    for draft in found.drafts:
        for source, marked, ref in draft.marks:
            if not MARK[source](marked, ref):
                raise _raced()
    audit.record("billing.run.started", "invoice_run", row.id,
                 {"through": through.isoformat(), "drafts": len(invoices), "exceptions": len(found.exceptions)},
                 actor_id=actor.identity_id)  # fmt: skip
    return row


def _exceptions(run: InvoiceRun) -> list[RunException]:
    wanted = [uuid.UUID(e["agreement_id"]) for e in run.exceptions]
    refs = commercial.agreement_refs(wanted)
    names = crm.company_names([r.company_id for r in refs.values()])
    out = []
    for e, key in zip(run.exceptions, wanted, strict=True):
        ref = refs[key]
        company = names.get(ref.company_id, ("", ""))
        out.append(RunException(e["code"], key, ref.number, ref.name, company[0], company[1], e["minutes"],
                                e.get("amount_minor", 0),                                e["currency"]))  # fmt: skip
    return out


def _row_values(
    run: InvoiceRun, statuses: Sequence[str], people: dict[uuid.UUID, directory.MemberRef]
) -> dict[str, Any]:
    by = people.get(run.created_by_id)
    return {
        "id": run.id, "legal_entity_id": run.legal_entity_id, "through": run.through, "created_at": run.created_at,
        "created_by_name": by.name if by else "", "drafts": sum(s == "draft" for s in statuses),
        "invoices": sum(s == "issued" for s in statuses),
    }  # fmt: skip


def get_run(actor: Actor, run_id: uuid.UUID) -> RunView:
    run = InvoiceRun.objects.filter(id=run_id).first()
    if run is None:
        raise Problem("not_found")
    rows = Invoice.objects.filter(scope_filter(actor, READ, Invoice), run=run).exclude(status="void")
    found = list(rows.select_related("company", "agreement", "legal_entity").order_by("company__name_en", "id"))
    return RunView(**_row_values(run, [i.status for i in found], directory.members([run.created_by_id])),
                   exceptions=_exceptions(run), proposals=rows_of(actor, found))  # fmt: skip


def list_runs(actor: Actor) -> list[RunRow]:
    runs = list(InvoiceRun.objects.order_by("-created_at", "-id")[:50])
    statuses: dict[uuid.UUID | None, list[str]] = defaultdict(list)
    for run_id, status in Invoice.objects.filter(run__in=runs).values_list("run_id", "status"):
        statuses[run_id].append(status)
    people = directory.members(r.created_by_id for r in runs)
    return [RunRow(**_row_values(r, statuses[r.id], people)) for r in runs]
