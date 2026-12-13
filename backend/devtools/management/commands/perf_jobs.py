"""Time the background jobs of the performance scenarios on the perf database (S1.13 part 3; TEST_STRATEGY §5).

    reconcile   PT-5: the nightly analytics reconciliation of the large tenant (target: under 15 minutes)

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


JOBS = {"reconcile": (reconcile, 15 * 60)}  # name: (job, target in seconds)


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
