"""Ask an organization for break-glass support access (FR-IAM-06, SOD-7). Its Owners are told and one approves.

manage.py request_support_access <organization id> <operator email> --reason TEXT [--hours 1..72]
"""

import uuid
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from kernel.problems import Problem
from kernel.tenancy import tenant_context

from ... import support


class Command(BaseCommand):
    help = "Ask an organization's Owner for read-only support access, at most 72 hours."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("organization", type=uuid.UUID)
        parser.add_argument("operator")
        parser.add_argument("--reason", required=True)
        parser.add_argument("--hours", type=int, default=24)

    def handle(self, *args: Any, **options: Any) -> None:
        with tenant_context(options["organization"]):
            try:
                access = support.request(options["operator"], options["reason"], options["hours"])
            except Problem as exc:
                raise CommandError(f"{exc}: {exc.errors}") from exc
        self.stdout.write(f"requested {access.id}: waiting for the Owner's approval")
