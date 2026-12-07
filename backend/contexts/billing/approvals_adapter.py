"""Issuing a large invoice on the approvals engine (SOD-5): anyone who may issue invoices, never the person who set its
amounts or who asks."""

from contexts.approvals.application.registry import Subject, register_subject

from .application import invoices
from .policies import ISSUE


def register() -> None:
    register_subject(Subject(
        request_type=invoices.REQUEST_TYPE, title_en="Invoice", title_ar="فاتورة",
        decisions=("approve", "return"), comment_required=("return",),
        default_steps=[{"rules": [f"permission:{ISSUE}"], "sla_hours": 24}],
        current_version=invoices.version_of, on_decided=invoices.on_decided, can_decide=invoices.may_decide,
        link=lambda i: f"/invoices/{i}", attributes_doc={"base_total_minor": "total in the company's currency"},
    ))  # fmt: skip
