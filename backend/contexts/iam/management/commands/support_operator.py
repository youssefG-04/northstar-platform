"""Mark a Northstar staff identity as an operator who may ask for support access (SOD-7), or unmark it.

    manage.py support_operator <email> [--remove]

Being an operator opens no organization: each access is asked for, with a reason, and approved by its Owner.
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from ...models import Identity


class Command(BaseCommand):
    help = "Mark or unmark a Northstar operator (break-glass support access, SOD-7)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("email")
        parser.add_argument("--remove", action="store_true")

    def handle(self, *args: Any, **options: Any) -> None:
        identity = Identity.objects.filter(email=options["email"].strip().lower()).first()
        if identity is None:
            raise CommandError("No identity has this e-mail address; the operator signs up first.")
        identity.is_operator = not options["remove"]
        identity.save(update_fields=["is_operator"])
        self.stdout.write(f"{identity.email}: {'operator' if identity.is_operator else 'not an operator'}")
