"""Keeping the read models current (ADR-0017, ADR-0041).

- Source events (time approved, invoices, credit notes, expenses, leave) ask for a rebuild. Requests within a short
  window share one rebuild, so a Monday of timesheet approvals costs one rebuild, not hundreds.
- Each rebuild announces budgets and allowances that newly reached 80% or 100% (FR-ANA-02), once per threshold.
- The nightly job reconciles: it compares the stored totals with a fresh rebuild and records any drift, which means
  an event was missed.
- A tenant that was never built is built on first read.
"""

import logging
from datetime import date
from typing import Any

from django.core.cache import cache

from contexts.commercial.application import billing as commercial
from contexts.crm.application.companies import account_managers
from contexts.delivery.application import facts as delivery
from kernel import clock, outbox
from kernel.jobs import tenant_task
from kernel.tenancy import require_organization_id

from ..domain import figures
from ..infrastructure import projections
from ..infrastructure.models import Burn, Refresh

log = logging.getLogger(__name__)
DEBOUNCE_SECONDS = 30


def refresh(today: date | None = None) -> projections.Totals:
    totals, burns = projections.rebuild(today)
    _announce(burns)
    return totals


def ensure_built() -> Refresh:
    """The tenant's refresh record, building the read models first if they never were."""
    row = Refresh.objects.first()
    if row is None:
        refresh()
        row = Refresh.objects.get()
    return row


def _pending_key() -> str:
    return f"ns:{require_organization_id()}:analytics:pending"


def request_refresh() -> None:
    """Ask for a rebuild soon; a request while one is already waiting adds nothing."""
    if cache.add(_pending_key(), "1", timeout=DEBOUNCE_SECONDS * 10):
        rebuild_task.apply_async(kwargs={"organization_id": str(require_organization_id())}, countdown=DEBOUNCE_SECONDS)


@tenant_task("analytics.rebuild", autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def rebuild_task() -> dict[str, int]:
    cache.delete(_pending_key())  # changes from now on ask for another rebuild
    return refresh().as_dict()


def reconcile(today: date | None = None) -> dict[str, Any]:
    """Nightly: rebuild, and record where the stored figures had drifted from their sources."""
    before = projections.stored_totals().as_dict()
    after = refresh(today).as_dict()
    drift = {key: {"stored": before[key], "source": after[key]} for key in after if before[key] != after[key]}
    row = Refresh.objects.get()
    row.reconciled_at, row.drift = clock.now(), drift
    row.save(update_fields=["reconciled_at", "drift"])
    if drift:
        log.warning("analytics read models drifted from their sources", extra={"drift": drift})
    return drift


def _announce(burns: list[tuple[Burn, int]]) -> None:
    due: list[tuple[Burn, int]] = []
    for burn, previous in burns:
        current = figures.burn_bp(burn.used_minutes, burn.budget_minutes)
        reached = figures.crossed(previous, current.value or 0) if current.available else []
        if reached:
            due.append((burn, reached[-1]))
    if not due:
        return
    projects = [b.subject_id for b, _ in due if b.kind == "project"]
    agreements = {
        a.id: a for a in commercial.billable_agreements([b.subject_id for b, _ in due if b.kind == "retainer"])
    }
    names = delivery.project_names(projects)
    managers = delivery.project_managers(projects)
    account = account_managers(b.company_id for b, _ in due if b.company_id)
    for burn, threshold in due:
        if burn.kind == "project":
            number, name = names.get(burn.subject_id, ("", ""))
            recipients = [managers[burn.subject_id]] if burn.subject_id in managers else []
            link = f"/projects/{burn.subject_id}"
        else:
            agreement = agreements.get(burn.subject_id)
            number, name = (agreement.number, agreement.name) if agreement else ("", "")
            recipients = [account[burn.company_id]] if burn.company_id in account else []
            link = f"/agreements/{burn.subject_id}"
        outbox.emit("analytics.burn_threshold", {
            "kind": burn.kind, "subject_id": str(burn.subject_id), "number": number, "name": name,
            "threshold": threshold // 100, "used_hours": round(burn.used_minutes / 60, 1),
            "budget_hours": round(burn.budget_minutes / 60, 1), "recipients": [str(r) for r in recipients],
            "link": link,
        })  # fmt: skip
        burn.notified_bp = threshold
        burn.save(update_fields=["notified_bp"])
