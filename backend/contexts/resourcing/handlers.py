"""What happens elsewhere and changes the schedule (S1.6b; BUSINESS_WORKFLOW_MAP 2.3).

- Approved leave that leaves someone with more confirmed work than capacity tells the managers of that work.
- A lost deal or a closed project frees the weeks still ahead that were planned for it.
"""

import uuid
from datetime import date

from kernel.events import Event, subscribe

from .application import bookings


@subscribe("people.leave_approved")
def leave_approved(event: Event) -> None:
    bookings.report_conflicts(uuid.UUID(event.payload["membership_id"]), date.fromisoformat(event.payload["start"]),
                              date.fromisoformat(event.payload["end"]))  # fmt: skip


@subscribe("crm.opportunity_lost")
def deal_lost(event: Event) -> None:
    bookings.release(opportunity_id=uuid.UUID(event.payload["opportunity_id"]))


@subscribe("delivery.project_closed")
def project_closed(event: Event) -> None:
    bookings.release(project_id=uuid.UUID(event.payload["project_id"]))
