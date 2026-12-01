"""Who may upload into, and read from, each file context (ADR-0009 with ADR-0014).

The module that owns the records a file belongs to registers its context with the policy for it, for example
"people.documents" (HR and the person) or "delivery.deliverables" (project members). A context nobody registered
accepts no uploads and serves no downloads: fail closed. S0.7 registers "personal" (only the uploader).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from contexts.iam.policy import Actor

if TYPE_CHECKING:
    from .models import File


@dataclass(frozen=True)
class ContextPolicy:
    can_upload: Callable[[Actor], bool]
    can_read: Callable[[Actor, "File"], bool]


_CONTEXTS: dict[str, ContextPolicy] = {}


def register(context: str, policy: ContextPolicy) -> None:
    if context in _CONTEXTS:
        raise ValueError(f"file context {context!r} is already registered")
    _CONTEXTS[context] = policy


def policy_for(context: str) -> ContextPolicy | None:
    return _CONTEXTS.get(context)


register(
    "personal",
    ContextPolicy(
        can_upload=lambda actor: True,
        can_read=lambda actor, file: file.uploaded_by_id == actor.membership_id,
    ),
)
