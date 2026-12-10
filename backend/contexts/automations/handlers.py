"""The budget and retainer alert (FR-ANA-02), announced by analytics and sent here so it can be turned off with the
other automations (FR-AUT-01)."""

from contexts.notifications.services import notify
from kernel.events import Event, subscribe

from .application.automations import enabled
from .domain.rules import BUDGET_THRESHOLDS


@subscribe("analytics.burn_threshold")
def burn_threshold(event: Event) -> None:
    """A project budget or a retainer allowance reached 80% or 100%; its manager hears once."""
    if not enabled(BUDGET_THRESHOLDS):
        return
    params = {k: event.payload[k] for k in ("kind", "number", "name", "threshold", "used_hours", "budget_hours")}
    notify(event.payload["recipients"], "analytics.burn_threshold", params, event_id=event.id,
           link=str(event.payload["link"]))  # fmt: skip
