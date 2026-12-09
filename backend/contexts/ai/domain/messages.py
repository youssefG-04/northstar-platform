"""What the assistant exchanges with a language model, whatever the provider (ADR-0015). Pure Python.

A provider adapter turns a Request into the provider's own call and its reply into a Completion. `raw` carries the
provider's own form of an assistant turn (for Claude, its content blocks with thinking), so it can be sent back as it
came.
"""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Effort = Literal["low", "medium", "high"]
Stop = Literal["end", "tool_use", "max_tokens", "refusal"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # a JSON schema of an object


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Image:
    media_type: str  # image/png, image/jpeg or image/webp
    data: bytes


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant", "tool"]
    text: str = ""
    images: tuple[Image, ...] = ()  # on a user message: pictures the model looks at (receipts)
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str = ""  # on a tool message: the call it answers
    name: str = ""  # on a tool message: the tool
    raw: Any = None  # on an assistant message: the provider's own content, sent back unchanged


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
        )


@dataclass(frozen=True)
class Request:
    system: str
    messages: tuple[Message, ...]
    tools: tuple[ToolSpec, ...]
    answer_schema: dict[str, Any] | None  # the answer's JSON schema, when the reply must follow it
    effort: Effort = "medium"


@dataclass(frozen=True)
class Completion:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    stop: Stop = "end"
    usage: Usage = field(default_factory=Usage)
    raw: Any = None
    refusal_category: str = ""


class Provider(Protocol):
    name: str  # "local", "claude" or "scripted"
    model: str
    formats_with_tools: bool  # True: the answer schema can be sent with the tools; False: asked for at the end

    def complete(self, request: Request) -> Completion: ...


class ProviderUnavailable(Exception):
    """The model could not be reached or failed; there is no answer, and none is made up."""
