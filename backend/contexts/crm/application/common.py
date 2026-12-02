"""Helpers shared by the company and contact use cases."""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError, models, transaction

from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from kernel.problems import Problem

from ..domain.records import FieldError
from ..policies import READ

# Unique constraint -> the input field it protects (for the rare race the pre-check could not see).
CONSTRAINT_FIELDS = {
    "crm_company_name_en_key_uniq": "name_en",
    "crm_company_name_ar_key_uniq": "name_ar",
    "crm_company_domain_uniq": "website",
    "crm_company_tax_id_uniq": "tax_id",
    "crm_contact_email_uniq": "email",
    "crm_contact_phone_key_uniq": "phone",
    "crm_lead_email_uniq": "email",
    "crm_lead_phone_key_uniq": "phone",
}


@dataclass(frozen=True)
class Member:
    id: uuid.UUID
    name: str
    email: str


def members(ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, Member]:
    return {k: Member(v.id, v.name, v.email) for k, v in directory.members(ids).items()}


def invalid(errors: Iterable[FieldError]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": e.field, "code": e.code} for e in errors])


def duplicates[M: models.Model](
    actor: Actor,
    model: type[M],
    keys: Mapping[str, tuple[str, str]],
    exclude: uuid.UUID | None = None,
    read: str = READ,
) -> Problem | None:
    """L-1: reject a record whose duplicate keys match another in the organization.

    The answer names the existing record only when the caller may read it, so a duplicate check never reveals a
    record outside the caller's scope beyond the fact that the value is taken.
    """
    if not keys:
        return None
    query = models.Q()
    for column, value in keys.values():
        query |= models.Q(**{column: value})
    found = list(model._default_manager.filter(query).exclude(pk=exclude).only("id", *(c for c, _ in keys.values())))
    if not found:
        return None
    readable = set(
        model._default_manager.filter(scope_filter(actor, read, model), pk__in=[r.pk for r in found]).values_list(
            "pk", flat=True
        )
    )
    hits = []
    for field, (column, value) in keys.items():
        for row in found:
            if getattr(row, column) == value:
                hits.append({"field": field, **({"id": str(row.pk)} if row.pk in readable else {})})
                break
    return Problem(
        "conflict.duplicate",
        errors=[{"field": h["field"], "code": "duplicate"} for h in hits],
        extra={"duplicates": hits},
    )


def save_unique(obj: models.Model, **kwargs: Any) -> None:
    """Save in a savepoint; a unique-key race becomes conflict.duplicate instead of a server error."""
    try:
        with transaction.atomic():
            obj.save(**kwargs)
    except IntegrityError as exc:
        field = next((f for name, f in CONSTRAINT_FIELDS.items() if name in str(exc)), "")
        raise Problem("conflict.duplicate", errors=[{"field": field, "code": "duplicate"}] if field else None) from None


def plain(values: Mapping[str, Any]) -> dict[str, Any]:
    """JSON-safe copy for audit records (UUIDs as strings)."""

    def one(v: Any) -> Any:
        if isinstance(v, uuid.UUID):
            return str(v)
        if isinstance(v, list | tuple):
            return [one(x) for x in v]
        return v

    return {k: one(v) for k, v in values.items()}


def check_version(current: int, expected: int | None) -> None:
    """Optimistic concurrency (API_SPECIFICATION §3: PATCH with If-Match -> 412 on mismatch)."""
    if expected is None:
        raise Problem("conflict.precondition_required")
    if expected != current:
        raise Problem("conflict.version_mismatch", extra={"current_version": current})
