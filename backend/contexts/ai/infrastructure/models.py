"""Persistence of the AI assistant (S1.11; DATABASE_ARCHITECTURE §3: ai_conversations, ai_tool_calls, ai_usage).

What is kept, and for how long (AI_GOVERNANCE §6): questions and the answers shown, the tools called with their
arguments and outcome (never their results), and usage for metering. Conversations are deleted after
RETENTION_DAYS; usage rows hold no content and are kept for billing.
"""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

PROVIDERS = ("local", "claude")
OUTCOMES = ("answered", "refused", "limit", "too_long", "unavailable", "unanswered")
TOOL_OUTCOMES = ("ok", "forbidden", "invalid", "not_found", "failed", "unknown_tool")


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


class AiSettings(TenantModel):
    """Off until an Owner turns it on, after reading the disclosure of the chosen provider (ADR-0015 §3)."""

    enabled = models.BooleanField(default=False)
    provider = models.CharField(max_length=20, choices=_choices(PROVIDERS), default="local")
    disclosure = models.CharField(max_length=40, blank=True, default="")  # the version accepted when turned on
    monthly_questions = models.PositiveIntegerField(null=True, blank=True)  # the hard cap; empty: the allowance
    changed_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    changed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="ai_settings_one"),
        ]


class Conversation(TenantModel):
    """One person's conversation with the assistant; nobody else reads it."""

    membership = TenantForeignKey("iam.Membership", related_name="+")
    title = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "membership", "-updated_at"], name="ai_conversation_mine"),
        ]


class Turn(TenantModel):
    """A question and what was shown in answer: the checked envelope, and the sources it cites."""

    conversation = TenantForeignKey(Conversation, on_delete=models.CASCADE, related_name="turns")
    question = models.TextField()
    language = models.CharField(max_length=5, default="en")
    answer = models.JSONField(default=dict)
    sources = models.JSONField(default=dict)  # {"S1": {"tool", "link"}}: where each cited source can be seen
    outcome = models.CharField(max_length=20, choices=_choices(OUTCOMES))
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=100)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        indexes: ClassVar[list[Any]] = [models.Index(fields=["organization", "created_at"], name="ai_turn_month")]


class ToolCallLog(TenantModel):
    """A tool the model called, with its arguments and outcome; the result itself is not kept."""

    turn = TenantForeignKey(Turn, on_delete=models.CASCADE, related_name="tool_calls")
    source = models.CharField(max_length=8)
    tool = models.CharField(max_length=80)
    arguments = models.JSONField(default=dict)
    outcome = models.CharField(max_length=20, choices=_choices(TOOL_OUTCOMES))
    flagged = models.BooleanField(default=False)  # the result held text that reads like an instruction
    duration_ms = models.PositiveIntegerField(default=0)


class Usage(TenantModel):
    """Metering, one row per question (FR-AI-03): tokens, model and time; no content."""

    membership = TenantForeignKey("iam.Membership", related_name="+")
    feature = models.CharField(max_length=40, default="assistant")
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=100)
    calls = models.PositiveIntegerField(default=0)  # requests to the model
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cache_read_tokens = models.PositiveIntegerField(default=0)
    cache_write_tokens = models.PositiveIntegerField(default=0)
    duration_ms = models.PositiveIntegerField(default=0)
    outcome = models.CharField(max_length=20, choices=_choices(OUTCOMES))
    refusal_category = models.CharField(max_length=40, blank=True, default="")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        indexes: ClassVar[list[Any]] = [models.Index(fields=["organization", "created_at"], name="ai_usage_month")]
