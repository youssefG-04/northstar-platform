"""The client's desk: what waits for them across the agency's work (FR-POR-02). Deliverables, proposals and change
orders each stay in the context that owns them; here they get one shape."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from contexts.billing.application import client as billing
from contexts.commercial.application import client as commercial
from contexts.delivery.application import client_reviews as delivery
from contexts.iam.policy import Actor
from kernel.problems import Problem

Kind = Literal["deliverable", "proposal", "change_order"]
CAPABILITY: dict[Kind, str] = {
    "deliverable": "portal.approvals", "proposal": "commercial.proposals", "change_order": "commercial.change_orders",
}  # fmt: skip


@dataclass(frozen=True)
class Item:
    kind: Kind
    id: uuid.UUID
    version: int  # what a decision names (N-4)
    title: str
    number: str
    status: Literal["open", "approved", "changes_requested", "declined"]
    due_on: date | None
    currency: str
    total_minor: int | None
    at: datetime


def check(actor: Actor, kind: Kind) -> None:
    if not actor.scopes(f"{CAPABILITY[kind]}:portal"):
        raise Problem("not_found")


def of_deliverable(r: delivery.ClientItem) -> Item:
    return Item("deliverable", r.id, r.number, r.title, "", r.status, r.due_on, "", None,  # type: ignore[arg-type]
                r.decided_at or r.requested_at)  # fmt: skip


def of_document(d: commercial.Document) -> Item:
    status: Literal["open", "approved", "declined"] = "approved" if d.status == "accepted" else d.status
    return Item(d.kind, d.id, d.version, d.title, d.number, status, d.valid_until, d.currency, d.total_minor,
                d.updated_at)  # fmt: skip


def items(actor: Actor, company_id: uuid.UUID, *, waiting: bool) -> list[Item]:
    found: list[Item] = []
    if actor.scopes("portal.approvals:portal"):
        found += [of_deliverable(r) for r in delivery.for_client(company_id, waiting=waiting)]
    for d in commercial.documents(company_id, waiting=waiting):
        if actor.scopes(f"{CAPABILITY[d.kind]}:portal"):
            found.append(of_document(d))
    if waiting:  # what is due first comes first
        return sorted(found, key=lambda i: (i.due_on or date.max, i.at))
    return sorted(found, key=lambda i: i.at, reverse=True)[:100]


def owed(actor: Actor, company_id: uuid.UUID) -> list[billing.Statement]:
    if not actor.scopes("finance.invoices:portal"):
        return []
    return billing.statements(company_id)
