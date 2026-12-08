"""The source events that change analytics figures (ADR-0017): each asks for a rebuild, shared by requests that
arrive close together. The nightly reconciliation catches anything missed."""

from kernel.events import Event, subscribe

from .application.refresh import request_refresh

SOURCES = (
    "approvals.decided",  # timesheets and expenses approved or returned
    "billing.invoice_issued",
    "billing.credit_note_issued",
    "expenses.expense_approved",
    "people.leave_approved",
    "people.leave_cancelled",
    "delivery.project_created",
    "delivery.project_closed",
    "commercial.agreement_activated",
    "commercial.agreement_changed",
)


def _changed(event: Event) -> None:
    request_refresh()


for _event_type in SOURCES:
    subscribe(_event_type)(_changed)
