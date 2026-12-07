"""Expenses API (S1.7c). Decisions are taken in the approvals inbox."""

import re
import uuid
from dataclasses import asdict
from datetime import date
from typing import Literal

from django.http import HttpRequest, HttpResponse
from ninja import Field, Router, Schema
from ninja.params import HeaderEx, P, QueryEx
from ninja.responses import Status

from contexts.iam import policy

from ..application import expenses
from ..policies import READ, SUBMIT

router = Router(tags=["expenses"])
IfMatch = HeaderEx[str | None, P(alias="If-Match")]
Category = Literal["travel", "accommodation", "meals", "production", "software", "printing", "other"]
ExpenseStatus = Literal["draft", "submitted", "approved", "rejected"]


def _lock(if_match: str | None) -> int | None:
    if if_match is None:
        return None
    match = re.fullmatch(r'\s*(?:W/)?"?(\d{1,9})"?\s*', if_match)
    return int(match.group(1)) if match else -1


class ExpenseIn(Schema):
    category: Category
    description: str = Field(..., max_length=300)
    spent_on: date
    currency: str = Field(..., max_length=3)
    amount_minor: int = Field(..., gt=0, le=10**13)  # as paid, tax included
    project_id: uuid.UUID | None = None
    rebill: bool = False  # the project's client pays it back
    receipt_id: uuid.UUID | None = None  # a file uploaded with the context "expenses.receipts"
    no_receipt_reason: str = Field("", max_length=300)


class ExpenseOut(Schema):
    id: uuid.UUID
    membership_id: uuid.UUID
    person_name: str
    project_id: uuid.UUID | None
    project_name: str
    category: Category
    description: str
    spent_on: date
    currency: str
    amount_minor: int
    rebill: bool
    billed: bool
    receipt_id: uuid.UUID | None
    no_receipt_reason: str
    status: ExpenseStatus
    decided_by_name: str
    decision_comment: str
    approval_id: uuid.UUID | None
    version: int
    can_edit: bool
    can_recall: bool
    can_decide: bool


class ExpenseProjectOut(Schema):
    id: uuid.UUID
    name: str
    for_client: bool


class ExpenseOptionsOut(Schema):
    projects: list[ExpenseProjectOut]
    currencies: list[str]


def _expense(view: expenses.ExpenseView, response: HttpResponse) -> ExpenseOut:
    response["ETag"] = f'"{view.version}"'
    return ExpenseOut.model_validate(asdict(view))


@router.get("/expenses", response=list[ExpenseOut])
@policy.permission(READ)
def list_expenses(
    request: HttpRequest,
    view: Literal["own", "others"] = "own",
    status: QueryEx[Literal["", "draft", "submitted", "approved", "rejected"], P(alias="filter[status]")] = "",
) -> list[ExpenseOut]:
    """One's own expenses, or the submitted ones of other people within reach."""
    rows = expenses.list_expenses(policy.current_actor(request), others=view == "others", status=status)
    return [ExpenseOut.model_validate(asdict(r)) for r in rows]


@router.get("/expenses/options", response=ExpenseOptionsOut)
@policy.permission(SUBMIT)
def expense_options(request: HttpRequest) -> ExpenseOptionsOut:
    found = expenses.options(policy.current_actor(request))
    projects = [ExpenseProjectOut(id=p.id, name=p.name, for_client=p.company_id is not None) for p in found.projects]
    return ExpenseOptionsOut(projects=projects, currencies=found.currencies)


@router.post("/expenses", response={201: ExpenseOut})
@policy.permission(SUBMIT)
def create_expense(request: HttpRequest, response: HttpResponse, payload: ExpenseIn) -> Status[ExpenseOut]:
    return Status(201, _expense(expenses.create(policy.current_actor(request), payload.model_dump()), response))


@router.get("/expenses/{expense_id}", response=ExpenseOut)
@policy.permission(READ)
def get_expense(request: HttpRequest, response: HttpResponse, expense_id: uuid.UUID) -> ExpenseOut:
    return _expense(expenses.get_expense(policy.current_actor(request), expense_id), response)


@router.put("/expenses/{expense_id}", response=ExpenseOut)
@policy.permission(SUBMIT)
def update_expense(
    request: HttpRequest, response: HttpResponse, expense_id: uuid.UUID, payload: ExpenseIn, if_match: IfMatch = None
) -> ExpenseOut:
    """Change one's own draft or rejected expense."""
    data, actor = payload.model_dump(), policy.current_actor(request)
    return _expense(expenses.update(actor, expense_id, data, lock=_lock(if_match)), response)


@router.delete("/expenses/{expense_id}", response={204: None})
@policy.permission(SUBMIT)
def remove_expense(request: HttpRequest, expense_id: uuid.UUID, if_match: IfMatch = None) -> Status[None]:
    expenses.remove(policy.current_actor(request), expense_id, lock=_lock(if_match))
    return Status(204, None)


@router.post("/expenses/{expense_id}/submit", response=ExpenseOut)
@policy.permission(SUBMIT)
def submit_expense(
    request: HttpRequest, response: HttpResponse, expense_id: uuid.UUID, if_match: IfMatch = None
) -> ExpenseOut:
    """Send it for approval, with its receipt or the reason there is none."""
    return _expense(expenses.submit(policy.current_actor(request), expense_id, lock=_lock(if_match)), response)


@router.post("/expenses/{expense_id}/recall", response=ExpenseOut)
@policy.permission(SUBMIT)
def recall_expense(
    request: HttpRequest, response: HttpResponse, expense_id: uuid.UUID, if_match: IfMatch = None
) -> ExpenseOut:
    return _expense(expenses.recall(policy.current_actor(request), expense_id, lock=_lock(if_match)), response)
