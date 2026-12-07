"""What delivery publishes to a client reaches that client's portal users by e-mail, in their language."""

from contexts.notifications.services import notify
from kernel.events import Event, subscribe

from . import access


def _tell(event: Event, kind: str) -> None:
    notify(access.members(event.payload["company_id"]), kind, {"title": event.payload["title"]}, event_id=event.id,
           link=f"/approvals/deliverable/{event.payload['review_id']}")  # fmt: skip


@subscribe("delivery.client_review_requested")
def waiting(event: Event) -> None:
    _tell(event, "portal.waiting")


@subscribe("delivery.client_answered")
def answered(event: Event) -> None:
    _tell(event, "portal.message")
