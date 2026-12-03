"""Approvals API (S1.2): the inbox, one's own requests, one request, deciding, and the chains (org settings)."""

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from django.http import HttpRequest
from ninja import Field, Router, Schema
from ninja.responses import Status

from contexts.iam import policy

from ..application import engine

router = Router(tags=["approvals"])
SETTINGS = "org.settings:manage"


class ApprovalStepOut(Schema):
    position: int
    rule: str
    status: str
    approvers: list[str]
    decided_by: str
    comment: str
    decided_at: datetime | None
    due_at: datetime | None


class ApprovalOut(Schema):
    id: uuid.UUID
    request_type: str
    title_en: str
    title_ar: str
    subject_id: uuid.UUID
    summary: str
    summary_ar: str
    status: str
    requester: str
    created_at: datetime
    decided_at: datetime | None
    link: str
    decisions: list[str]
    comment_required: list[str]
    can_decide: bool
    steps: list[ApprovalStepOut]


class ApprovalDecisionIn(Schema):
    decision: Literal["approve", "reject", "return"]
    comment: str = Field("", max_length=5000)


class ConditionSchema(Schema):
    field: str = Field(max_length=40)
    op: Literal["gt", "gte", "lt", "lte", "eq"]
    value: float


class ChainStepSchema(Schema):
    rules: list[str] = Field(min_length=1, max_length=4)
    when: list[ConditionSchema] = Field(default_factory=list, max_length=4)
    sla_hours: int | None = Field(None, ge=1, le=720)


class ChainOut(Schema):
    id: uuid.UUID
    request_type: str
    title_en: str
    title_ar: str
    valid_from: datetime
    steps: list[ChainStepSchema]
    fallback: str
    in_force: bool


class ChainIn(Schema):
    request_type: str = Field(max_length=40)
    valid_from: datetime
    steps: list[ChainStepSchema] = Field(min_length=1, max_length=8)
    fallback: str = Field("role:owner", max_length=80)


def _out(value: Any) -> ApprovalOut:
    return ApprovalOut.model_validate(asdict(value))


@router.get("/approvals/inbox", response=list[ApprovalOut])
@policy.member()
def inbox(request: HttpRequest) -> list[ApprovalOut]:
    """What waits for my decision now."""
    return [_out(r) for r in engine.inbox(policy.current_actor(request))]


@router.get("/approvals/mine", response=list[ApprovalOut])
@policy.member()
def mine(request: HttpRequest) -> list[ApprovalOut]:
    return [_out(r) for r in engine.mine(policy.current_actor(request))]


@router.get("/approvals/chains", response=list[ChainOut])
@policy.permission(SETTINGS)
def list_chains(request: HttpRequest) -> list[ChainOut]:
    return [ChainOut.model_validate(asdict(p)) for p in engine.list_policies()]


@router.post("/approvals/chains", response={201: ChainOut})
@policy.permission(SETTINGS)
def add_chain(request: HttpRequest, payload: ChainIn) -> Status[ChainOut]:
    view = engine.add_policy(
        policy.current_actor(request), payload.request_type, payload.valid_from,
        [s.model_dump() for s in payload.steps], payload.fallback,
    )  # fmt: skip
    return Status(201, ChainOut.model_validate(asdict(view)))


@router.get("/approvals/{request_id}", response=ApprovalOut)
@policy.member()
def get_request(request: HttpRequest, request_id: uuid.UUID) -> ApprovalOut:
    """Participants only (requester, approvers); everyone else gets 404."""
    return _out(engine.get(policy.current_actor(request), request_id))


@router.post("/approvals/{request_id}/decide", response=ApprovalOut)
@policy.member()
def decide(request: HttpRequest, request_id: uuid.UUID, payload: ApprovalDecisionIn) -> ApprovalOut:
    """Who may decide is the chain's business (SOD-1 included), checked by the engine for this request."""
    actor = policy.current_actor(request)
    engine.decide(actor, request_id, decision=payload.decision, comment=payload.comment)
    return _out(engine.get(actor, request_id))
