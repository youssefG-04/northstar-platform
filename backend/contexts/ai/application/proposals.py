"""Proposals: changes the assistant prepared, which only the person who asked can make (SOD-6; AI_GOVERNANCE §4).

- **Prepared, not made.** The dry run checked the change with the service's own rules and rolled it back.
- **Confirmed by the same person, within 24 hours.** Nobody else sees or confirms another person's proposals. After
  24 hours it has expired: the records may have moved on, so the person asks again.
- **Made with their rights, on the record as it was.** Confirming runs the same service again as the person, with the
  version the proposal was prepared on: if the record changed since, or the person may no longer make the change,
  it fails and says why. Nothing is retried, and nothing else runs.
- **Audited.** Confirming, and dismissing, are recorded with the tool and its outcome; the service's own audit records
  the change itself.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction

from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..infrastructure.models import Proposal
from . import tools

LIFETIME = timedelta(hours=24)


@dataclass(frozen=True)
class ChangeView:
    field: str
    kind: str
    before: str
    after: str


@dataclass(frozen=True)
class ProposalView:
    id: uuid.UUID
    tool: str
    subject: str
    changes: list[ChangeView]
    status: str  # proposed, done, failed, dismissed or expired
    error: str  # why it failed: changed, forbidden, gone, invalid or failed
    link: str
    expires_at: str


def expired(p: Proposal) -> bool:
    return p.status == "proposed" and clock.now() >= p.created_at + LIFETIME


def view(p: Proposal) -> ProposalView:
    return ProposalView(
        id=p.id,
        tool=p.tool,
        subject=p.subject,
        changes=[ChangeView(c["field"], c["kind"], c["before"], c["after"]) for c in p.changes],
        status="expired" if expired(p) else p.status,
        error=p.error,
        link=p.link,
        expires_at=(p.created_at + LIFETIME).isoformat(),
    )


def _mine(actor: Actor, proposal_id: uuid.UUID) -> Proposal:
    p = Proposal.objects.select_for_update().filter(id=proposal_id, membership_id=actor.membership_id).first()
    if p is None:
        raise Problem("not_found")
    if p.status != "proposed":
        raise Problem("ai.proposal_decided")
    if expired(p):
        raise Problem("ai.proposal_expired")
    return p


def _reason(exc: Problem) -> str:
    if exc.code.startswith("conflict."):
        return "changed"
    return {403: "forbidden", 404: "gone"}.get(exc.status, "invalid" if exc.status in (400, 409, 422) else "failed")


@transaction.atomic
def confirm(actor: Actor, proposal_id: uuid.UUID, *, ai_on: bool) -> ProposalView:
    """Make the change as `actor`. A refusal is kept on the proposal (failed, with why), not raised."""
    p = _mine(actor, proposal_id)
    if not ai_on:
        raise Problem("ai.off")
    tool = tools.REGISTRY.get(p.tool)
    try:
        if tool is None or not tool.writes or not tool.allowed(actor):
            raise Problem("policy.forbidden")
        with transaction.atomic():
            effect = tool.handler(actor, p.lock, **p.arguments)
    except Problem as exc:
        p.status, p.error = "failed", _reason(exc)
    else:
        p.status, p.link = "done", effect.link[:300]
    p.decided_at = clock.now()
    p.save(update_fields=["status", "error", "link", "decided_at"])
    audit.record(
        "ai.proposal_confirmed", "ai_proposal", p.id, {"tool": p.tool, "status": p.status, "error": p.error},
        actor_id=actor.identity_id,
    )  # fmt: skip
    return view(p)


@transaction.atomic
def dismiss(actor: Actor, proposal_id: uuid.UUID) -> ProposalView:
    p = _mine(actor, proposal_id)
    p.status, p.decided_at = "dismissed", clock.now()
    p.save(update_fields=["status", "decided_at"])
    audit.record("ai.proposal_dismissed", "ai_proposal", p.id, {"tool": p.tool}, actor_id=actor.identity_id)
    return view(p)
