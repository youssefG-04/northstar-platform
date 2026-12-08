"""Domain events that notify people (SOD-2 Owner alerts; file scan outcomes)."""

from contexts.iam.catalogue import ROLES
from kernel.events import Event, subscribe

from .services import notify

PRIVILEGED = (
    "iam.privileged_grant_requested",
    "iam.privileged_grant_applied",
    "iam.privileged_grant_confirmed",
    "iam.privileged_grant_rejected",
    "iam.privileged_role_revoked",
    "iam.ownership_transferred",
)


def _owners_alert(event: Event) -> None:
    """SOD-2: every privileged grant notifies all Owners (in-app and e-mail)."""
    params = {k: v for k, v in event.payload.items() if k != "notify_membership_ids"}
    role = ROLES.get(str(params.get("role", "")))
    if role:
        params |= {"role_name_en": role.name_en, "role_name_ar": role.name_ar}
    notify(
        event.payload.get("notify_membership_ids", []),
        event.type,
        params,
        event_id=event.id,
        link="/settings/members",
    )


for _event_type in PRIVILEGED:
    subscribe(_event_type)(_owners_alert)


@subscribe("files.file_scanned")
def file_problem(event: Event) -> None:
    """The uploader hears about files that did not pass; clean files need no message."""
    if event.payload.get("status") in ("quarantined", "rejected"):
        notify(
            [event.payload["uploaded_by"]],
            f"files.{event.payload['status']}",
            {"name": event.payload.get("name", ""), "reason": event.payload.get("reason", "")},
            event_id=event.id,
        )


# approvals (S1.2) --------------------------------------------------------------------------------------------------

OUTCOMES = {
    "approved": ("Approved", "تمت الموافقة"),
    "rejected": ("Rejected", "مرفوض"),
    "returned": ("Returned for changes", "أُعيد للتعديل"),
}


@subscribe("approvals.step_pending")
def approval_waiting(event: Event) -> None:
    """The approvers of the step now waiting (permission rules have no list: their holders see it in the inbox)."""
    notify(event.payload.get("approvers", []), "approvals.step_pending", {"summary": event.payload["summary"]},
           event_id=event.id, link="/approvals")  # fmt: skip


@subscribe("approvals.step_overdue")
def approval_overdue(event: Event) -> None:
    notify(event.payload.get("approvers", []), "approvals.step_overdue", {"summary": event.payload["summary"]},
           event_id=event.id, link="/approvals")  # fmt: skip


@subscribe("resourcing.overbooked")
def overbooked(event: Event) -> None:
    """Approved leave left someone with more confirmed work than capacity: the managers of that work replan it."""
    notify(event.payload["managers"], "resourcing.overbooked",
           {"name": event.payload["name"], "week": event.payload["week"]},
           event_id=event.id, link=f"/schedule?from={event.payload['week']}")  # fmt: skip


@subscribe("billing.einvoice_rejected")
def einvoice_rejected(event: Event) -> None:
    """N-8: whoever issued the document hears that the tax authority refused it."""
    notify([event.payload["issued_by"]], "billing.einvoice_rejected", {"number": event.payload["number"]},
           event_id=event.id, link=f"/invoices/{event.payload['invoice_id']}")  # fmt: skip


@subscribe("approvals.decided")
def approval_decided(event: Event) -> None:
    en, ar = OUTCOMES.get(str(event.payload.get("status")), ("Decided", "تم البت"))
    notify([event.payload["requester"]], "approvals.decided",
           {"summary": event.payload["summary"], "status_en": en, "status_ar": ar},
           event_id=event.id, link=str(event.payload.get("link") or "/approvals"))  # fmt: skip


# client portal (S1.9) ------------------------------------------------------------------------------------------------


@subscribe("delivery.client_decided")
def client_decided(event: Event) -> None:
    """The person who asked the client, and the one who made the work."""
    kind = "delivery.client_approved" if event.payload["status"] == "approved" else "delivery.client_changes"
    notify(event.payload["recipients"], kind, {"title": event.payload["title"]},
           event_id=event.id, link=f"/deliverables/{event.payload['deliverable_id']}")  # fmt: skip


@subscribe("delivery.client_commented")
def client_commented(event: Event) -> None:
    notify(event.payload["recipients"], "delivery.client_commented", {"title": event.payload["title"]},
           event_id=event.id, link=f"/deliverables/{event.payload['deliverable_id']}")  # fmt: skip


# analytics (S1.10) ---------------------------------------------------------------------------------------------------


@subscribe("analytics.burn_threshold")
def burn_threshold(event: Event) -> None:
    """FR-ANA-02: a project budget or a retainer allowance reached 80% or 100%; its manager hears once."""
    params = {k: event.payload[k] for k in ("kind", "number", "name", "threshold", "used_hours", "budget_hours")}
    notify(event.payload["recipients"], "analytics.burn_threshold", params, event_id=event.id,
           link=str(event.payload["link"]))  # fmt: skip
