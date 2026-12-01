"""Relay committed outbox events to the broker (ADR-0007). Safe to run several copies (FOR UPDATE SKIP LOCKED)."""

import time
from typing import Any

from django.core.management.base import BaseCommand

from kernel.events import dispatch_event
from kernel.outbox import OutboxMessage, relay_batch


def enqueue(message: OutboxMessage) -> None:
    dispatch_event.delay(
        {
            "id": str(message.id),
            "organization_id": str(message.organization_id),
            "event_type": message.event_type,
            "payload": dict(message.payload),
            "occurred_at": message.occurred_at.isoformat(),
        }
    )


class Command(BaseCommand):
    help = "Publish committed outbox events to the broker, continuously (or once with --once)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--once", action="store_true", help="relay one batch and exit")
        parser.add_argument("--batch", type=int, default=100)
        parser.add_argument("--idle-seconds", type=float, default=1.0)

    def handle(self, *args: Any, **options: Any) -> None:
        while True:
            sent = relay_batch(enqueue, limit=options["batch"])
            if options["once"]:
                self.stdout.write(f"relayed {sent} event(s)")
                return
            if sent == 0:
                time.sleep(options["idle_seconds"])
