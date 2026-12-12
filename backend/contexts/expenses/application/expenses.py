"""Expenses (FR-FIN-08; S-54): people record what they spent with its receipt and send it for approval (SOD-1). One
marked for the client goes on their next invoice once it is approved (N-10)."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.db import transaction
from django.db.models import Q

from contexts.approvals.application import engine as approvals
from contexts.delivery.application import facts as delivery
from contexts.files import services as files
from contexts.files.access import ContextPolicy
from contexts.files.access import register as register_files
from contexts.finance.application import fx
from contexts.finance.application import setup as finance
from contexts.iam import directory
from contexts.iam.policy import Actor, can, scope_filter
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..infrastructure.models import CATEGORIES, Expense
from ..policies import APPROVE, READ, SUBMIT

REQUEST_TYPE = "expense"
FILE_CONTEXT = "expenses.receipts"
OPEN = ("draft", "rejected")


def invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


@dataclass(frozen=True)
class ExpenseView:
    id: uuid.UUID
    membership_id: uuid.UUID
    person_name: str
    project_id: uuid.UUID | None
    project_name: str
    category: str
    description: str
    spent_on: date
    currency: str
    amount_minor: int
    rebill: bool
    billed: bool
    receipt_id: uuid.UUID | None
    no_receipt_reason: str
    status: str
    decided_by_name: str
    decision_comment: str
    approval_id: uuid.UUID | None
    version: int
    can_edit: bool
    can_recall: bool
    can_decide: bool


@dataclass(frozen=True)
class ExpenseOptions:
    """What the form offers: the projects one works on, and the currencies in use."""

    projects: list[delivery.ProjectRef]
    currencies: list[str]


def options(actor: Actor) -> ExpenseOptions:
    entities = [e.base_currency for e in finance.list_entities() if not e.archived]
    foreign = [r.currency for r in fx.list_rates()]
    return ExpenseOptions(delivery.own_projects(actor.membership_id), list(dict.fromkeys([*entities, *foreign])))


def _readable(actor: Actor) -> Q:
    """One's own expenses, and the submitted ones of others within reach: a draft is nobody else's business."""
    return scope_filter(actor, READ, Expense) & (Q(membership_id=actor.membership_id) | ~Q(status="draft"))


def _views(actor: Actor, rows: Sequence[Expense]) -> list[ExpenseView]:
    people = directory.members([m for e in rows for m in (e.membership_id, e.decided_by_id)])
    projects = delivery.project_refs([e.project_id for e in rows if e.project_id])
    waiting = {e.id for e in rows if e.status == "submitted"}
    others = Expense.objects.filter(scope_filter(actor, APPROVE, Expense), id__in=waiting)
    decide = set(others.exclude(membership_id=actor.membership_id).values_list("id", flat=True))
    pending = approvals.pending_ids(REQUEST_TYPE, waiting)

    def name(membership_id: uuid.UUID | None) -> str:
        return people[membership_id].name if membership_id in people else ""

    out = []
    for e in rows:
        mine = e.membership_id == actor.membership_id
        project = projects.get(e.project_id) if e.project_id else None
        out.append(ExpenseView(
            e.id, e.membership_id, name(e.membership_id), e.project_id, project.name if project else "", e.category,
            e.description, e.spent_on, e.currency, e.amount_minor, e.rebill, e.billed_ref is not None, e.receipt_id,
            e.no_receipt_reason, e.status, name(e.decided_by_id), e.decision_comment, pending.get(e.id), e.version,
            mine and e.status in OPEN, mine and e.status == "submitted", e.id in decide,
        ))  # fmt: skip
    return out


def list_expenses(actor: Actor, *, others: bool = False, status: str = "") -> list[ExpenseView]:
    rows = Expense.objects.filter(_readable(actor))
    own = Q(membership_id=actor.membership_id)
    rows = rows.exclude(own) if others else rows.filter(own)
    if status:
        rows = rows.filter(status=status)
    return _views(actor, list(rows.order_by("-spent_on", "-id")[:500]))


def waiting(actor: Actor) -> int:
    """Submitted expenses one can read that nobody has decided yet: rebillable ones wait to be billed."""
    return Expense.objects.filter(_readable(actor), status="submitted").count()


def get_expense(actor: Actor, expense_id: uuid.UUID) -> ExpenseView:
    found = list(Expense.objects.filter(_readable(actor), id=expense_id))
    if not found:
        raise Problem("not_found")
    return _views(actor, found)[0]


def _own(actor: Actor, expense_id: uuid.UUID, lock: int | None, statuses: Sequence[str], refusal: str) -> Expense:
    expense = Expense.objects.select_for_update().filter(id=expense_id, membership_id=actor.membership_id).first()
    if expense is None:
        raise Problem("not_found")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != expense.version:
        raise Problem("conflict.version_mismatch")
    if expense.status not in statuses:
        raise Problem("state.invalid_transition", refusal)
    return expense


def _receipt(actor: Actor, file_id: uuid.UUID) -> uuid.UUID:
    f = files.readable(actor, file_id)  # 404 when not the actor's to read
    if f.context != FILE_CONTEXT or f.uploaded_by_id != actor.membership_id:
        raise invalid(("receipt_id", "invalid_file"))
    if f.status in ("quarantined", "rejected"):
        raise invalid(("receipt_id", "file_blocked"))
    return f.id


def receipt_content(actor: Actor, file_id: uuid.UUID, limit: int) -> tuple[bytes, str]:
    """The person's own receipt, uploaded for an expense, to read it into a draft (S1.11 part 3)."""
    if not actor.scopes(SUBMIT):
        raise Problem("policy.forbidden")
    _receipt(actor, file_id)
    return files.content(actor, file_id, limit, purpose="receipt_reading")


def categories() -> tuple[str, ...]:
    return CATEGORIES


def _apply(actor: Actor, expense: Expense, data: Mapping[str, Any]) -> None:
    errors = []
    expense.description = str(data["description"]).strip()
    if not expense.description:
        errors.append(("description", "required"))
    expense.category, expense.spent_on = data["category"], data["spent_on"]
    if expense.spent_on > clock.now().date() + timedelta(days=1):
        errors.append(("spent_on", "future_date"))
    expense.currency, expense.amount_minor = data["currency"], data["amount_minor"]
    if not finance.CURRENCY.fullmatch(expense.currency):
        errors.append(("currency", "invalid_currency"))
    expense.project_id, expense.rebill = data.get("project_id"), bool(data.get("rebill"))
    project = next((p for p in delivery.own_projects(actor.membership_id) if p.id == expense.project_id), None)
    if expense.project_id and project is None:
        errors.append(("project_id", "not_on_team"))
    elif expense.rebill and (project is None or project.company_id is None):
        errors.append(("rebill", "client_project_required"))
    if errors:
        raise invalid(*errors)
    if data.get("receipt_id") != expense.receipt_id:
        expense.receipt_id = _receipt(actor, data["receipt_id"]) if data.get("receipt_id") else None
    expense.no_receipt_reason = str(data.get("no_receipt_reason") or "").strip()


@transaction.atomic
def create(actor: Actor, data: Mapping[str, Any]) -> ExpenseView:
    expense = Expense(membership_id=actor.membership_id)
    _apply(actor, expense, data)
    expense.save(force_insert=True)
    audit.record("expenses.expense.created", "expense", expense.id,
                 {"amount_minor": expense.amount_minor, "currency": expense.currency},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_expense(actor, expense.id)


@transaction.atomic
def update(actor: Actor, expense_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None) -> ExpenseView:
    expense = _own(actor, expense_id, lock, OPEN, "A submitted expense no longer changes. Recall it first.")
    _apply(actor, expense, data)
    expense.version += 1
    expense.save()
    audit.record("expenses.expense.updated", "expense", expense.id,
                 {"fields": sorted(data), "amount_minor": expense.amount_minor},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_expense(actor, expense.id)


@transaction.atomic
def remove(actor: Actor, expense_id: uuid.UUID, *, lock: int | None) -> None:
    expense = _own(actor, expense_id, lock, OPEN, "Only a draft or a rejected expense can be removed.")
    audit.record("expenses.expense.removed", "expense", expense.id, {"amount_minor": expense.amount_minor},
                 actor_id=actor.identity_id)  # fmt: skip
    expense.delete()


@transaction.atomic
def submit(actor: Actor, expense_id: uuid.UUID, *, lock: int | None) -> ExpenseView:
    """Send it for approval, with its receipt or the reason there is none."""
    expense = _own(actor, expense_id, lock, OPEN, "This expense was already submitted.")
    if expense.receipt_id:
        _receipt(actor, expense.receipt_id)  # scanned meanwhile
    elif not expense.no_receipt_reason:
        raise invalid(("receipt_id", "receipt_required"))
    expense.status, expense.version = "submitted", expense.version + 1
    expense.decided_by, expense.decided_at, expense.decision_comment = None, None, ""
    expense.save()
    amount = expense.amount_minor / 10 ** fx.minor_digits(expense.currency)
    summary = f"{expense.description[:200]}: {amount:,.2f} {expense.currency}"
    approvals.submit(REQUEST_TYPE, expense.id, version=expense.version, requester=expense.membership_id,
                     summary=summary, attributes={"amount": amount})  # fmt: skip
    audit.record("expenses.expense.submitted", "expense", expense.id,
                 {"amount_minor": expense.amount_minor, "currency": expense.currency},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_expense(actor, expense.id)


@transaction.atomic
def recall(actor: Actor, expense_id: uuid.UUID, *, lock: int | None) -> ExpenseView:
    expense = _own(actor, expense_id, lock, ("submitted",), "Only an expense waiting for approval can be recalled.")
    approvals.cancel(REQUEST_TYPE, expense.id)
    expense.status, expense.version = "draft", expense.version + 1
    expense.save()
    return get_expense(actor, expense.id)


# approval ---------------------------------------------------------------------------------------------------------


def version_of(expense_id: uuid.UUID) -> int | None:
    return Expense.objects.filter(id=expense_id).values_list("version", flat=True).first()


def may_decide(actor: Actor, permission: str, expense_id: uuid.UUID) -> bool:
    expense = Expense.objects.filter(id=expense_id).first()
    return expense is not None and can(actor, permission, expense)


def on_decided(actor: Actor, expense_id: uuid.UUID, decision: str, comment: str) -> None:
    expense = Expense.objects.select_for_update().get(id=expense_id)
    expense.status = "approved" if decision == "approve" else "rejected"
    expense.decided_by_id, expense.decided_at = actor.membership_id, clock.now()
    expense.decision_comment, expense.version = comment, expense.version + 1
    expense.save()
    audit.record(f"expenses.expense.{expense.status}", "expense", expense.id, {"comment": comment},
                 actor_id=actor.identity_id)  # fmt: skip
    if expense.status == "approved":
        outbox.emit("expenses.expense_approved", {"expense_id": str(expense.id)})


# receipts ---------------------------------------------------------------------------------------------------------


def _can_read(actor: Actor, file: Any) -> bool:
    if file.uploaded_by_id == actor.membership_id:
        return True
    return Expense.objects.filter(_readable(actor), receipt_id=file.id).exists()


register_files(FILE_CONTEXT, ContextPolicy(can_upload=lambda a: bool(a.scopes(SUBMIT)), can_read=_can_read))
