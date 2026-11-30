"""Transactional outbox (BACKEND_ARCHITECTURE §6).

emit() writes the event in the caller's tenant transaction, so it commits or rolls back with the business change.
relay_batch() runs as the owner role across tenants: FOR UPDATE SKIP LOCKED lets several relays run in parallel,
and a failure while publishing rolls the whole batch back (at-least-once delivery; consumers deduplicate by id).
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.db import transaction

from . import clock
from .models import OutboxEvent


@dataclass(frozen=True)
class OutboxMessage:
    id: uuid.UUID
    organization_id: uuid.UUID
    event_type: str
    payload: Mapping[str, Any]
    occurred_at: datetime


def emit(event_type: str, payload: Mapping[str, Any]) -> uuid.UUID:
    event = OutboxEvent(event_type=event_type, payload=dict(payload))
    event.save(force_insert=True)
    return event.id


def relay_batch(publish: Callable[[OutboxMessage], None], *, limit: int = 100, using: str = "owner") -> int:
    with transaction.atomic(using=using):
        rows = list(
            OutboxEvent.objects.using(using)
            .select_for_update(skip_locked=True)
            .filter(published_at__isnull=True)
            .order_by("id")[:limit]
        )
        for row in rows:
            publish(OutboxMessage(row.id, row.organization_id, row.event_type, row.payload, row.occurred_at))
        if rows:
            OutboxEvent.objects.using(using).filter(id__in=[r.id for r in rows]).update(published_at=clock.now())
    return len(rows)
