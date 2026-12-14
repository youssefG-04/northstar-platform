"""Proposals and change orders in the client portal (FR-POR-02): what was sent to a company, and its decision, bound to
the version it read (N-4). The portal resolved the company for the signed-in client user; nothing unsent or belonging to
another company is ever returned (SOD-8)."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from django.utils import translation

from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..infrastructure.models import ChangeOrder, Proposal
from . import decisions
from .proposals import invalid

Kind = Literal["proposal", "change_order"]
OPEN = ("sent",)
DECIDED = {"proposal": ("accepted", "declined"), "change_order": ("client_approved", "declined", "applied")}


@dataclass(frozen=True)
class Document:
    kind: Kind
    id: uuid.UUID
    version: int
    number: str
    title: str
    status: Literal["open", "accepted", "declined"]
    currency: str
    total_minor: int
    valid_until: date | None
    updated_at: datetime


@dataclass(frozen=True)
class DocumentDetail:
    document: Document
    view: decisions.DecisionView
    decided_by_name: str


def _document(target: Proposal | ChangeOrder) -> Document:
    status: Literal["open", "accepted", "declined"] = (
        "open" if target.status == "sent" else "declined" if target.status == "declined" else "accepted"
    )
    if isinstance(target, Proposal):
        return Document("proposal", target.id, target.version_lock, target.number, target.title, status,
                        target.currency, target.total_minor, target.valid_until, target.updated_at)  # fmt: skip
    return Document("change_order", target.id, target.version_lock, target.number, target.title, status,
                    target.agreement.currency, target.delta_total_minor, None, target.updated_at)  # fmt: skip


def documents(company_id: uuid.UUID, *, waiting: bool) -> list[Document]:
    proposals = Proposal.objects.filter(company_id=company_id, status__in=OPEN if waiting else DECIDED["proposal"])
    if waiting:
        proposals = proposals.filter(valid_until__gte=clock.now().date())
    changes = ChangeOrder.objects.filter(
        agreement__company_id=company_id, status__in=OPEN if waiting else DECIDED["change_order"]
    )
    rows: list[Proposal | ChangeOrder] = [
        *proposals.order_by("-updated_at")[:100],
        *changes.select_related("agreement").order_by("-updated_at")[:100],
    ]
    return sorted((_document(r) for r in rows), key=lambda d: d.updated_at, reverse=True)


def _target(company_id: uuid.UUID, kind: Kind, target_id: uuid.UUID, *, lock: bool = False) -> Proposal | ChangeOrder:
    model: type[Proposal] | type[ChangeOrder] = Proposal if kind == "proposal" else ChangeOrder
    owner = "company_id" if kind == "proposal" else "agreement__company_id"
    if not model.objects.filter(id=target_id, status__in=(*OPEN, *DECIDED[kind]), **{owner: company_id}).exists():
        raise Problem("not_found")
    return decisions.locked(model, target_id)


def document(company_id: uuid.UUID, kind: Kind, target_id: uuid.UUID) -> DocumentDetail:
    """In the language the client reads the portal in, as its PDF link: the lines and the agency's name in Arabic for
    an Arabic reader, whichever language the document was written or sent in (each falls back to the other)."""
    target = _target(company_id, kind, target_id)
    reader = "ar" if (translation.get_language() or "").startswith("ar") else "en"
    return DocumentDetail(_document(target), decisions.describe(target, reader), target.decided_by_name)


def pdf(company_id: uuid.UUID, kind: Kind, target_id: uuid.UUID, lang: str) -> tuple[str, bytes]:
    return decisions.document(_target(company_id, kind, target_id), lang)


def decide(
    actor: Actor, company_id: uuid.UUID, kind: Kind, target_id: uuid.UUID, *, version: int, accept: bool, name: str,
    comment: str, ip: str, user_agent: str,
) -> DocumentDetail:  # fmt: skip
    """The same evidence as a decision link keeps: who, when, from where."""
    target = _target(company_id, kind, target_id)
    if version != target.version_lock:
        raise Problem("conflict.version_mismatch", extra={"current_version": target.version_lock, "rule": "N-4"})
    if not accept and not comment.strip():
        raise invalid(("comment", "required"))
    decisions.record(target, accept=accept, name=name, comment=comment)
    audit.record("commercial.portal.decided", kind, target.id,
                 {"accepted": accept, "signer": name[:200], "comment": comment.strip()[:5000], "ip": ip[:64],
                  "user_agent": user_agent[:300]}, actor_id=actor.identity_id)  # fmt: skip
    return document(company_id, kind, target_id)
