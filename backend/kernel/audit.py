"""Append-only audit trail (SECURITY_ARCHITECTURE §7; DoD-7). Sensitive values are redacted before storage."""

import uuid
from collections.abc import Mapping
from typing import Any

from .models import AuditEvent

REDACTED = "[REDACTED]"
SENSITIVE_KEY_PARTS = (
    "password",
    "secret",
    "token",
    "api_key",
    "authorization",
    "otp",
    "salary",
    "national_id",
    "iban",
    "medical",
)


def _is_sensitive(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in SENSITIVE_KEY_PARTS)


def redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): REDACTED if _is_sensitive(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    return value


def record(
    action: str,
    target_type: str,
    target_id: object,
    changes: Mapping[str, Any] | None = None,
    *,
    actor_id: uuid.UUID | None = None,
    request_id: str = "",
) -> uuid.UUID:
    event = AuditEvent(
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        changes=redact(dict(changes or {})),
        actor_id=actor_id,
        request_id=request_id,
    )
    event.save(force_insert=True)
    return event.id
