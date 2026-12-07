"""Expenses on the approvals engine: decided by anyone who may approve that expense, never by the person who spent it
(SOD-1). An organization can add steps by amount."""

from contexts.approvals.application.registry import Subject, register_subject

from .application import expenses
from .policies import APPROVE


def register() -> None:
    register_subject(Subject(
        request_type=expenses.REQUEST_TYPE, title_en="Expense", title_ar="مصروف", decisions=("approve", "reject"),
        comment_required=("reject",), default_steps=[{"rules": [f"permission:{APPROVE}"], "sla_hours": 72}],
        current_version=expenses.version_of, on_decided=expenses.on_decided, can_decide=expenses.may_decide,
        link=lambda i: f"/expenses?expense={i}", attributes_doc={"amount": "the amount, in the expense's currency"},
    ))  # fmt: skip
