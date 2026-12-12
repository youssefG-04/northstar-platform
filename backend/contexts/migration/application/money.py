"""Part 5d of the import (FR-MIG-01; ADR-0051): what the interchange's invoices, payments and billing schedules
become, before anything is written. The billing context's legacy loader loads invoices, payments and their
allocations; the commercial one then loads each agreement's billing schedule, settled against the imported issued
invoices. A record they cannot load is kept aside with the importer's other held records.

Legacy project costs have no place in Northstar yet (vendor bills, FR-FIN-09, R2): they stay aside as they were, so
the reconciliation still finds them, and project profitability leaves them out meanwhile.
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from contexts.billing.application import legacy as billing_legacy
from contexts.commercial.application import legacy as commercial_legacy
from contexts.finance.domain.fx import minor_digits

from .reading import Interchange
from .reading import date_or_none as _date
from .reading import note as _note
from .reading import uuid_or_none as _uuid

Row = dict[str, Any]
COSTS = "finance.project_costs"  # kept aside whole until vendor bills (R2)


@dataclass
class MoneyPlan:
    invoices: tuple[billing_legacy.InvoiceIn, ...]
    payments: tuple[billing_legacy.PaymentIn, ...]
    allocations: tuple[billing_legacy.AllocationIn, ...]
    schedule: tuple[commercial_legacy.ScheduleItemIn, ...]
    rows: dict[tuple[str, uuid.UUID], Row] = field(default_factory=dict)  # to keep aside what does not load
    ids: dict[str, set[uuid.UUID]] = field(default_factory=dict)  # the interchange's records, by entity


def plan_money(src: Interchange, *, legal_entity_id: uuid.UUID, review: list[dict[str, Any]]) -> MoneyPlan:
    rows: dict[tuple[str, uuid.UUID], Row] = {}
    ids: dict[str, set[uuid.UUID]] = defaultdict(set)

    def keep(entity: str, row: Row) -> uuid.UUID:
        record_id = uuid.UUID(str(row["id"]))
        rows[(entity, record_id)] = row
        ids[entity].add(record_id)
        return record_id

    lines: dict[str, list[billing_legacy.LineIn]] = defaultdict(list)
    for r in src.entity(billing_legacy.LINES):
        lines[str(r["invoice_id"])].append(billing_legacy.LineIn(
            keep(billing_legacy.LINES, r), str(r.get("description_en") or ""), int(r.get("total_minor") or 0),
        ))  # fmt: skip
    invoices = tuple(
        billing_legacy.InvoiceIn(
            keep(billing_legacy.INVOICES, r), _uuid(r.get("legal_entity_id")) or legal_entity_id,
            _uuid(r.get("company_id")), _uuid(r.get("agreement_id")), str(r.get("number") or ""),
            str(r.get("status") or ""), _date(r.get("issue_date")), _date(r.get("due_date")),
            str(r.get("currency") or ""), int(r.get("total_minor") or 0), str(r.get("notes") or ""),
            tuple(lines.get(str(r["id"]), ())),
        )
        for r in src.entity(billing_legacy.INVOICES)
    )  # fmt: skip
    payments = tuple(
        billing_legacy.PaymentIn(
            keep(billing_legacy.PAYMENTS, r), legal_entity_id, _uuid(r.get("company_id")),
            _uuid(r.get("agreement_id")), str(r.get("currency") or ""), int(r.get("amount_minor") or 0),
            _date(r.get("received_date")), str(r.get("reference") or ""),
            f"LEGACY-{(r.get('legacy') or {}).get('id') or str(r['id'])[-8:]}", str(r.get("notes") or ""),
        )
        for r in src.entity(billing_legacy.PAYMENTS)
    )  # fmt: skip
    allocations = tuple(
        billing_legacy.AllocationIn(
            keep(billing_legacy.ALLOCATIONS, r), uuid.UUID(str(r["payment_id"])), _uuid(r.get("invoice_id")),
            int(r.get("amount_minor") or 0),
        )
        for r in src.entity(billing_legacy.ALLOCATIONS)
    )  # fmt: skip
    schedule = tuple(
        commercial_legacy.ScheduleItemIn(
            keep(commercial_legacy.SCHEDULE, r), uuid.UUID(str(r["agreement_id"])), int(r.get("sequence") or 0),
            int(r.get("amount_minor") or 0), None if r.get("percent") is None else int(r["percent"]),
            str(r.get("trigger") or ""),
        )
        for r in src.entity(commercial_legacy.SCHEDULE)
    )  # fmt: skip
    if costs := src.entity(COSTS):
        spent: Counter[str] = Counter()
        for c in costs:
            spent[str(c.get("currency") or "")] += int(c.get("amount_minor") or 0)
        detail = (f"{len(costs)} legacy project costs ({amounts(spent)}) are kept aside until vendor bills (R2): "
                  "project profitability leaves them out meanwhile")  # fmt: skip
        _note(review, COSTS, "confirm", detail)
    return MoneyPlan(invoices, payments, allocations, schedule, rows, dict(ids))


def amounts(by_currency: Counter[str] | dict[str, int]) -> str:
    """Money for the review queue: "EGP 1,250.00; USD 30.00"."""
    shown = [f"{c} {v / 10 ** minor_digits(c):,.{minor_digits(c)}f}" for c, v in sorted(by_currency.items()) if v]
    return "; ".join(shown) or "nothing"


def schedule_notes(
    schedules: list[commercial_legacy.Schedule], paid: dict[uuid.UUID, Counter[str]], review: list[dict[str, Any]]
) -> None:
    """One review item per agreement whose billing schedule was imported."""
    for s in schedules:
        detail = (f"agreement {s.number}: {s.items} billing schedule items imported, {s.settled} settled by imported "
                  f"invoices; {amounts({s.currency: s.open_minor})} open, due on the agreement's dates; payments "
                  f"received on it: {amounts(paid.get(s.agreement_id, Counter()))}. Confirm what was already billed "
                  "and the due dates before the next invoice run")  # fmt: skip
        _note(review, commercial_legacy.SCHEDULE, "confirm", detail, s.agreement_id)
