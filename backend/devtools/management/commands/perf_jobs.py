"""Time the background jobs of the performance scenarios on the perf database (S1.13 part 3; TEST_STRATEGY §5).

    reconcile   PT-5: the nightly analytics reconciliation of the large tenant (target: under 15 minutes)
    export      PT-6: the organization export of the large tenant, 150 people (target: under 15 minutes)
    numbering   PT-2, after the invoice runs: every legal entity's numbers have no gap, and every invoice issued with
                e-invoicing on has its submission (N-5, N-8); not timed

Runs the job itself, as the scheduler would, in the organization's tenant context, and prints and records how long it
took. Refuses to run unless the database name ends in "_perf".
"""

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from kernel import clock
from kernel.tenancy import tenant_context


def reconcile(organization_id: str) -> dict[str, Any]:
    from contexts.analytics.application import refresh

    with tenant_context(organization_id):
        drift = refresh.reconcile(clock.now().date())
    return {"drift": drift}


def export(organization_id: str) -> dict[str, Any]:
    """As the worker builds it: the Owner asks, then the archive is built and kept in storage (ADR-0048)."""
    from django.core.management import call_command
    from django.db import transaction

    from contexts.iam.models import Membership, MembershipRole
    from contexts.iam.policy import load_actor
    from contexts.lifecycle.application import exports

    call_command("dev_bucket", verbosity=0)
    with tenant_context(organization_id):
        owner_id = MembershipRole.objects.filter(template__key="owner").values_list("membership_id", flat=True).first()
        if owner_id is None:
            raise CommandError("the organization has no Owner")
        owner = Membership.objects.get(id=owner_id)
        with transaction.atomic():
            asked = exports.request(load_actor(owner, mfa_enabled=True))
        with transaction.atomic():
            built = exports.build(asked.id)
    assert built is not None
    if built.status != "ready":
        raise CommandError(f"the export {built.status}: {built.error}")
    return {"bytes": built.size_bytes, "counts": built.counts}


def numbering(_: str) -> dict[str, Any]:
    from contexts.billing.models import EInvoice, EInvoiceProfile, Invoice
    from kernel.schedule import organizations

    gaps: dict[str, list[int]] = {}
    issued = submitted = 0
    for organization in organizations():
        with tenant_context(organization):
            numbers: dict[str, list[int]] = {}  # "entity:prefix-series-year": the numbers taken
            for entity, number in Invoice.objects.filter(status="issued").values_list("legal_entity_id", "number"):
                series, _, value = number.rpartition("-")
                numbers.setdefault(f"{entity}:{series}", []).append(int(value))
            for key, values in numbers.items():
                missing = sorted(set(range(1, max(values) + 1)) - set(values))
                if missing or len(values) != len(set(values)):
                    gaps[key] = missing[:20]
            on = EInvoiceProfile.objects.filter(enabled=True).values_list("legal_entity_id", flat=True)
            due = Invoice.objects.filter(status="issued", legal_entity_id__in=list(on))
            issued += due.count()
            submitted += EInvoice.objects.filter(invoice__in=due, credit_note=None).values("invoice").distinct().count()
    if gaps or issued != submitted:
        raise CommandError(f"numbering gaps: {gaps}; e-invoiced {issued}, submitted {submitted}")
    return {"gaps": gaps, "einvoiced": issued, "submissions": submitted}


JOBS = {"reconcile": (reconcile, 15 * 60), "export": (export, 15 * 60), "numbering": (numbering, 15 * 60)}


class Command(BaseCommand):
    help = "Time a background job of the performance scenarios (development only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("job", choices=sorted(JOBS))
        parser.add_argument("--seed", required=True, help="the perf dataset's description (perf_seed --out)")
        parser.add_argument("--out", required=True, help="a directory for the result (JSON)")

    def handle(self, *args: Any, **options: Any) -> None:
        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith("_perf"):
            raise CommandError(f"refusing to run on {name!r}: set NS_DB_NAME to a database ending in _perf")
        seed = json.loads(Path(options["seed"]).read_text())
        job, target = JOBS[options["job"]]
        began = time.monotonic()
        detail = job(seed["organization"])
        took = time.monotonic() - began
        verdict = "PASS" if took < target else "FAIL"
        result = {"job": options["job"], "seconds": round(took, 2), "target_seconds": target, "verdict": verdict,
                  "counts": seed.get("counts", {}), **detail}  # fmt: skip
        out = Path(options["out"])
        out.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%S")
        (out / f"{options['job']}-{stamp}.json").write_text(json.dumps(result, indent=2, default=str))
        self.stdout.write(f"{verdict} {options['job']}: {took:.1f} s (target {target} s)")
        if verdict == "FAIL":
            raise CommandError(f"{options['job']} took longer than its target")
