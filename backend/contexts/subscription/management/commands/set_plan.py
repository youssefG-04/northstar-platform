"""Set an organization's plan by hand (S1.12 part 1; plans for the pilots are set by the operator in R1).

    manage.py set_plan <organization id> [--plan pilot] [--status trial|active] [--seats N] [--storage-gb N]
                       [--without ai,portal | --without ""] [--ends-on YYYY-MM-DD] [--note TEXT]

Unset options are left as they are; `--seats 0` is a real limit, `--seats -1` returns to the plan's own.
"""

import uuid
from datetime import date
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from kernel.problems import Problem
from kernel.tenancy import tenant_context

from ...application import entitlements


class Command(BaseCommand):
    help = "Set an organization's plan, seats, storage and features (audited)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("organization", type=uuid.UUID)
        parser.add_argument("--plan")
        parser.add_argument("--status")
        parser.add_argument("--seats", type=int)
        parser.add_argument("--storage-gb", type=int)
        parser.add_argument("--without")
        parser.add_argument("--ends-on", type=date.fromisoformat)
        parser.add_argument("--note")

    def handle(self, *args: Any, **options: Any) -> None:
        changes: dict[str, Any] = {k: options[k] for k in ("plan", "status", "note") if options[k] is not None}
        for key in ("seats", "storage_gb"):
            if options[key] is not None:
                changes[key] = None if options[key] < 0 else options[key]
        if options["without"] is not None:
            changes["without"] = [f.strip() for f in options["without"].split(",") if f.strip()]
        if options["ends_on"] is not None:
            changes["ends_on"] = options["ends_on"]
        with tenant_context(options["organization"]):
            try:
                entitlements.set_plan(changes)
            except Problem as exc:
                raise CommandError(f"{exc}: {exc.errors}") from exc
            e = entitlements.view()
        self.stdout.write(f"{e.plan} ({e.status}): {e.seats} seats, {e.storage_bytes} bytes, features {e.features}")
