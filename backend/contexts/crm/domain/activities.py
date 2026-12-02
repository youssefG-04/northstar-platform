"""Activities (FR-CRM-04): calls, meetings, e-mails and tasks linked to CRM records."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from .records import FieldError

KINDS = ("call", "meeting", "email", "task")
STATUSES = ("open", "done", "cancelled")
LINKS = ("company_id", "contact_id", "lead_id", "opportunity_id")


@dataclass(frozen=True)
class ActivityData:
    kind: str
    subject: str
    due_at: datetime | None
    notes: str


def clean_activity(raw: Mapping[str, object]) -> tuple[ActivityData | None, list[FieldError]]:
    errors = []
    kind = str(raw.get("kind") or "")
    if kind not in KINDS:
        errors.append(FieldError("kind", "invalid_choice"))
    subject = " ".join(str(raw.get("subject") or "").split())
    if not subject:
        errors.append(FieldError("subject", "required"))
    elif len(subject) > 200:
        errors.append(FieldError("subject", "too_long"))
    due = raw.get("due_at")
    due_at = None
    if isinstance(due, datetime):
        due_at = due
    elif due not in (None, ""):
        try:
            due_at = datetime.fromisoformat(str(due))
        except ValueError:
            errors.append(FieldError("due_at", "invalid_date"))
    if due_at is not None and due_at.tzinfo is None:
        errors.append(FieldError("due_at", "timezone_required"))
    notes = str(raw.get("notes") or "").strip()
    if len(notes) > 5000:
        errors.append(FieldError("notes", "too_long"))
    if errors:
        return None, errors
    return ActivityData(kind, subject, due_at, notes), []


def check_links(links: Mapping[str, object]) -> list[FieldError]:
    """An activity is linked to at least one CRM record (DOMAIN_MODEL §3.4)."""
    if not any(links.get(k) for k in LINKS):
        return [FieldError("links", "link_required")]
    return []
