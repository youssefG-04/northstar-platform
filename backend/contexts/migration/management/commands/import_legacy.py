"""Import an organization from the legacy platform (FR-MIG-01, N-24; ADR-0051).

    manage.py import_legacy <interchange dir> --signed-off-by "<who signed off the review queue, and when>"
        [--seats N] [--country EG] [--dry-run] [--report reconciliation.json]

The directory is the migration toolkit's output (docs/migration/tools: transform.py, then validate.py, which must
pass all 25 checks). Everything is loaded into a new organization in one transaction, or nothing is.
"""

import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from contexts.migration.application import importer
from contexts.migration.domain.interchange import InterchangeError


class Command(BaseCommand):
    help = "Import an organization from the legacy platform's interchange output into a new organization."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("directory", type=Path)
        parser.add_argument("--signed-off-by", required=True, help="who signed off the review queue, and when")
        parser.add_argument("--seats", type=int, default=None, help="the plan's seats, when its people need more")
        parser.add_argument("--country", default="", help="the legal entity's country, when the legacy has none")
        parser.add_argument("--dry-run", action="store_true", help="load, reconcile, then roll everything back")
        parser.add_argument("--report", type=Path, default=None, help="write the outcome as JSON here")

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            outcome = importer.run(
                options["directory"], signed_off_by=options["signed_off_by"], seats=options["seats"],
                country=options["country"], dry_run=options["dry_run"],
            )  # fmt: skip
        except importer.ReconciliationFailed as failed:
            self._report(failed.outcome, options["report"])
            raise CommandError(str(failed)) from None
        except InterchangeError as error:
            raise CommandError(str(error)) from None
        self._report(outcome, options["report"])
        verb = "would be imported (dry run: nothing was kept)" if outcome.dry_run else "imported"
        self.stdout.write(self.style.SUCCESS(f"{outcome.name} ({outcome.organization_id}) {verb}"))

    def _report(self, outcome: importer.Outcome, path: Path | None) -> None:
        for item in outcome.reconciliation:
            shown = item["after"] if not isinstance(item["after"], dict) else f"{len(item['after'])} values"
            self.stdout.write(f"{item['status']}  {item['item']}: {shown}")
        self.stdout.write(f"loaded: {json.dumps(outcome.counts)}")
        self.stdout.write(f"kept aside: {sum(outcome.held.values())} records in {len(outcome.held)} entities")
        self.stdout.write(f"review items: {len(outcome.review)}")
        if path is not None:
            body = {"organization_id": str(outcome.organization_id), "name": outcome.name, "dry_run": outcome.dry_run,
                    "counts": outcome.counts, "held": outcome.held, "reconciliation": outcome.reconciliation,
                    "review": outcome.review}  # fmt: skip
            path.write_text(json.dumps(body, indent=2, default=str))
