"""Domain-event consumers (ADR-0007): outbox -> relay -> broker -> handlers.

Modules subscribe handlers to event types. Delivery is at least once, so each (event, handler) pair is recorded in
kernel_processedevent in the same transaction as the handler's effects: a redelivered event is skipped by any
handler that already processed it, and a handler that failed is retried on its own.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from celery import shared_task
from django.db import IntegrityError, transaction

from .tenancy import tenant_context


@dataclass(frozen=True)
class Event:
    id: uuid.UUID
    organization_id: uuid.UUID
    type: str
    payload: Mapping[str, Any]
    occurred_at: str


Handler = Callable[[Event], None]
_HANDLERS: dict[str, dict[str, Handler]] = defaultdict(dict)


def subscribe(event_type: str) -> Callable[[Handler], Handler]:
    def decorator(handler: Handler) -> Handler:
        _HANDLERS[event_type][f"{handler.__module__}.{handler.__qualname__}"] = handler
        return handler

    return decorator


def handlers_for(event_type: str) -> dict[str, Handler]:
    return dict(_HANDLERS.get(event_type, {}))


@shared_task(name="kernel.dispatch_event", autoretry_for=(Exception,), retry_backoff=True, max_retries=8)
def dispatch_event(message: dict[str, Any]) -> list[str]:
    """Run every subscribed handler once for this event, each in its own tenant transaction."""
    from .models import ProcessedEvent

    event = Event(
        id=uuid.UUID(message["id"]),
        organization_id=uuid.UUID(message["organization_id"]),
        type=message["event_type"],
        payload=message["payload"],
        occurred_at=message["occurred_at"],
    )
    ran: list[str] = []
    for name, handler in handlers_for(event.type).items():
        with tenant_context(event.organization_id):
            try:
                with transaction.atomic():
                    ProcessedEvent.objects.create(event_id=event.id, handler=name)
            except IntegrityError:
                continue  # already processed by this handler
            handler(event)
            ran.append(name)
    return ran
