"""AI API (S1.11 parts 1 to 3; API_SPECIFICATION §5 "AI"; screens S-14, S-54 and S-74).

Asking needs `ai.assistant:use`; the assistant then reads only through the person's own tools. Settings and usage
need `org.settings`; only the Owner may turn the assistant on or change its provider (checked in the application).
Reading a receipt also needs the right to claim expenses, and only reads one's own receipt (checked in expenses).
"""

import uuid
from dataclasses import asdict
from datetime import date
from typing import Any, Literal

from django.http import HttpRequest
from ninja import Field, Router, Schema, Status

from contexts.iam import policy

from ..application import assistant, receipts

router = Router(tags=["ai"])
USE = "ai.assistant:use"
SETTINGS = "org.settings:manage"
Provider = Literal["local", "claude"]


class AiStatusOut(Schema):
    state: Literal["off", "ready", "over_cap"]
    provider: Provider
    model: str
    used: int
    cap: int
    resets_on: date


class AiSettingsOut(Schema):
    enabled: bool
    provider: Provider
    providers: list[Provider]
    model: str
    disclosure: str
    current_disclosure: str
    monthly_questions: int | None
    allowance: int
    cap: int
    used: int
    resets_on: date
    changed_by: str
    changed_at: str


class AiSettingsIn(Schema):
    enabled: bool
    provider: Provider = "local"
    monthly_questions: int | None = Field(default=None, ge=0, le=1_000_000)
    accept_disclosure: bool = False


class AiUsageMonthOut(Schema):
    month: str
    questions: int
    unavailable: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    people: int


class AiStatementOut(Schema):
    text: str
    sources: list[str]


class AiOperandOut(Schema):
    value: str
    source: str


class AiCalculationOut(Schema):
    label: str
    operation: Literal["sum", "difference", "ratio", "percent_change", "share"]
    unit: Literal["money", "hours", "count", "percent", "number"]
    result: str
    operands: list[AiOperandOut]


class AiAnswerOut(Schema):
    facts: list[AiStatementOut] = Field(default_factory=list)
    calculations: list[AiCalculationOut] = Field(default_factory=list)
    predictions: list[AiStatementOut] = Field(default_factory=list)
    recommendations: list[AiStatementOut] = Field(default_factory=list)
    not_found: str = ""
    left_out: int = 0  # statements not shown because a number in them could not be traced to a source


class AiSourceOut(Schema):
    id: str
    tool: str
    link: str


class AiChangeOut(Schema):
    field: str
    kind: Literal["text", "person", "date", "datetime", "priority", "category", "activity", "money", "hours"]
    before: str
    after: str


class AiProposalOut(Schema):
    id: uuid.UUID
    tool: str
    subject: str
    changes: list[AiChangeOut]
    status: Literal["proposed", "done", "failed", "dismissed", "expired"]
    error: Literal["", "changed", "forbidden", "gone", "invalid", "failed"]
    link: str
    expires_at: str


class AiTurnOut(Schema):
    id: uuid.UUID
    conversation_id: uuid.UUID
    question: str
    # pending: saved and being answered by a worker; read the conversation again until it is not pending
    outcome: Literal["answered", "refused", "limit", "too_long", "unavailable", "unanswered", "pending"]
    answer: AiAnswerOut
    sources: list[AiSourceOut]
    proposals: list[AiProposalOut]
    created_at: str


class AiConversationRowOut(Schema):
    id: uuid.UUID
    title: str
    updated_at: str


class AiConversationOut(Schema):
    id: uuid.UUID
    title: str
    turns: list[AiTurnOut]


class AiQuestionIn(Schema):
    question: str = Field(min_length=1, max_length=assistant.MAX_QUESTION)
    language: Literal["en", "ar"] = "en"
    page: str = Field(default="", max_length=200, pattern=r"^(/[\w\-/]*)?$")


def _turn(view: assistant.TurnView) -> AiTurnOut:
    return AiTurnOut.model_validate(asdict(view))


@router.get("/ai/status", response=AiStatusOut)
@policy.permission(USE, feature="ai")
def ai_status(request: HttpRequest) -> Any:
    """Whether the assistant can answer now: off, ready, or at this month's cap."""
    return asdict(assistant.status())


@router.get("/ai/settings", response=AiSettingsOut)
@policy.permission(SETTINGS, feature="ai")
def ai_settings(request: HttpRequest) -> Any:
    return asdict(assistant.settings_view())


@router.put("/ai/settings", response=AiSettingsOut)
@policy.permission(SETTINGS, feature="ai")
def save_ai_settings(request: HttpRequest, payload: AiSettingsIn) -> Any:
    """Turning it on, or moving it to another provider, needs the Owner and the disclosure accepted."""
    view = assistant.save_settings(policy.current_actor(request), **payload.model_dump())
    return asdict(view)


@router.get("/ai/usage", response=list[AiUsageMonthOut])
@policy.permission(SETTINGS, feature="ai")
def ai_usage(request: HttpRequest) -> Any:
    return [asdict(m) for m in assistant.usage()]


@router.get("/ai/conversations", response=list[AiConversationRowOut])
@policy.permission(USE, feature="ai")
def list_conversations(request: HttpRequest) -> Any:
    return [asdict(c) for c in assistant.conversations(policy.current_actor(request))]


@router.post("/ai/conversations", response={202: AiTurnOut})
@policy.permission(USE, feature="ai")
def start_conversation(request: HttpRequest, payload: AiQuestionIn) -> Status[AiTurnOut]:
    """A new conversation with its first question, pending: a worker answers it, and the conversation shows it."""
    view = assistant.ask(policy.current_actor(request), **payload.model_dump())
    return Status(202, _turn(view))


@router.get("/ai/conversations/{conversation_id}", response=AiConversationOut)
@policy.permission(USE, feature="ai")
def get_conversation(request: HttpRequest, conversation_id: uuid.UUID) -> Any:
    return asdict(assistant.conversation(policy.current_actor(request), conversation_id))


@router.post("/ai/conversations/{conversation_id}/messages", response={202: AiTurnOut})
@policy.permission(USE, feature="ai")
def ask_again(request: HttpRequest, conversation_id: uuid.UUID, payload: AiQuestionIn) -> Status[AiTurnOut]:
    """Another question in the conversation, pending as the first one is."""
    view = assistant.ask(policy.current_actor(request), conversation_id=conversation_id, **payload.model_dump())
    return Status(202, _turn(view))


@router.delete("/ai/conversations/{conversation_id}", response={204: None})
@policy.permission(USE)  # forgetting one's conversation stays possible when AI leaves the plan
def forget_conversation(request: HttpRequest, conversation_id: uuid.UUID) -> Status[None]:
    assistant.forget(policy.current_actor(request), conversation_id)
    return Status(204, None)


@router.post("/ai/proposals/{proposal_id}/confirm", response=AiProposalOut)
@policy.permission(USE, feature="ai")
def confirm_proposal(request: HttpRequest, proposal_id: uuid.UUID) -> Any:
    """Make a change the assistant prepared: only the person it was prepared for, within 24 hours, with their rights.
    A refusal (the record changed, the person may no longer do it) is returned on the proposal as failed."""
    return asdict(assistant.confirm(policy.current_actor(request), proposal_id))


@router.post("/ai/proposals/{proposal_id}/dismiss", response=AiProposalOut)
@policy.permission(USE, feature="ai")
def dismiss_proposal(request: HttpRequest, proposal_id: uuid.UUID) -> Any:
    return asdict(assistant.dismiss(policy.current_actor(request), proposal_id))


class AiReceiptIn(Schema):
    file_id: uuid.UUID


class AiReceiptOut(Schema):
    read_by: Literal["model", "text", "none"]
    merchant: str
    spent_on: str
    amount: str
    currency: str
    category: str


@router.post("/ai/receipts/read", response=AiReceiptOut)
@policy.permission(USE, feature="ai")
def read_receipt(request: HttpRequest, payload: AiReceiptIn) -> Any:
    """Read one's own receipt into suggested expense fields (S1.11 part 3). Nothing is saved: the form is filled and
    the person checks it. `read_by` is "none" when nothing could be read."""
    return asdict(receipts.read(policy.current_actor(request), payload.file_id))
