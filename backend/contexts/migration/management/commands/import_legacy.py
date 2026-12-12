"""Import an organization from the legacy platform (FR-MIG-01, N-24; ADR-0051).

    manage.py import_legacy <interchange dir> --signed-off-by "<who signed off the review queue, and when>"
        [--seats N] [--country EG] [--dry-run] [--report import.json | import.md]

The directory is the migration toolkit's output (docs/migration/tools: transform.py, then validate.py, which must
pass all 25 checks). Everything is loaded into a new organization in one transaction, or nothing is. The report is the
outcome as JSON, or, for a file ending in .md, the final reconciliation report: what was loaded and kept aside, each
reconciliation item, and the review queue counted by record type (its details stay in the organization).
"""

import json
from collections import Counter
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
        parser.add_argument("--report", type=Path, default=None, help="write the outcome here (JSON, or .md)")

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
        if path is not None and path.suffix == ".md":
            path.write_text(markdown(outcome))
        elif path is not None:
            body = {"organization_id": str(outcome.organization_id), "name": outcome.name, "dry_run": outcome.dry_run,
                    "counts": outcome.counts, "held": outcome.held, "reconciliation": outcome.reconciliation,
                    "review": outcome.review}  # fmt: skip
            path.write_text(json.dumps(body, indent=2, default=str))


def _shown(value: Any) -> str:
    if isinstance(value, dict) and len(value) > 4:
        return f"{len(value)} values"
    return f"`{json.dumps(value, sort_keys=True, default=str)}`"


def markdown(outcome: importer.Outcome) -> str:
    """The final reconciliation report (MIGRATION_STRATEGY §7): no personal details, only counts and totals."""
    failed = [r for r in outcome.reconciliation if r["status"] != "PASS"]
    out = [
        f"# Legacy import — {outcome.name}", "",
        f"Organization `{outcome.organization_id}`"
        + (" · dry run: everything was rolled back" if outcome.dry_run else ""), "",
        f"**{len(outcome.reconciliation) - len(failed)} reconciliation items passed, {len(failed)} failed.** "
        f"{sum(outcome.held.values())} records kept aside; {len(outcome.review)} review items.", "",
        "## Reconciliation", "", "| Item | Legacy | Northstar | Result |", "|---|---|---|---|",
    ]  # fmt: skip
    for r in outcome.reconciliation:
        before, after = r["before"], r["after"]
        if isinstance(before, dict) and isinstance(after, dict) and len(before) > 4 and before != after:
            differ = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            after = {k: after.get(k) for k in differ}
            before = {k: before.get(k) for k in differ}
        out.append(f"| {r['item']} | {_shown(before)} | {_shown(after)} | {r['status']} |")
    out += ["", "## Loaded", "", "| Records | Count |", "|---|---|"]
    out += [f"| {k.replace('_', ' ')} | {v} |" for k, v in outcome.counts.items()]
    out += ["", "## Kept aside", "", "| Entity | Records |", "|---|---|"]
    out += [f"| {k} | {v} |" for k, v in outcome.held.items()]
    review = Counter((str(r.get("entity") or ""), str(r.get("kind") or "")) for r in outcome.review)
    out += ["", "## Review queue", "", "| Entity | Kind | Items |", "|---|---|---|"]
    out += [f"| {e} | {k} | {n} |" for (e, k), n in sorted(review.items())]
    return "\n".join(out) + "\n"
