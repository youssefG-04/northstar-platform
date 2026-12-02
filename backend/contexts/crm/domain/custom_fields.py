"""Custom fields (FR-CRM roadmap S1.3): tenant-defined fields on companies, contacts, leads and opportunities.

Values live in each record's `custom` JSON object, keyed by the definition's key, and are validated here against the
active definitions; unknown keys are refused, so a typo can never create data nobody can see.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from .records import FieldError

ENTITIES = ("companies", "contacts", "leads", "opportunities")
KINDS = ("text", "number", "date", "select", "checkbox")
KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_PER_ENTITY = 50


@dataclass(frozen=True)
class FieldSpec:
    key: str
    kind: str
    required: bool
    options: tuple[str, ...]  # option codes for "select"


def check_definition(
    entity: str, key: str, kind: str, label_en: str, label_ar: str, options: Sequence[Mapping[str, str]]
) -> list[FieldError]:
    errors = []
    if entity not in ENTITIES:
        errors.append(FieldError("entity", "invalid_choice"))
    if not KEY.match(key):
        errors.append(FieldError("key", "invalid_key"))
    if kind not in KINDS:
        errors.append(FieldError("kind", "invalid_choice"))
    if not (label_en.strip() or label_ar.strip()):
        errors.append(FieldError("label_en", "name_required"))
    if kind == "select":
        codes = [o.get("value", "") for o in options]
        if not codes or len(codes) > 50 or len(set(codes)) != len(codes) or not all(KEY.match(c) for c in codes):
            errors.append(FieldError("options", "invalid_options"))
    elif options:
        errors.append(FieldError("options", "options_only_for_select"))
    return errors


def clean_values(
    specs: Sequence[FieldSpec], values: Mapping[str, Any] | None
) -> tuple[dict[str, Any], list[FieldError]]:
    """Validated, normalized values: text (≤ 500), number (decimal string), date (ISO), select (option code),
    checkbox (bool). Empty values are dropped; required fields must be present."""
    values = dict(values or {})
    by_key = {s.key: s for s in specs}
    errors = [FieldError(f"custom.{k}", "unknown_field") for k in values if k not in by_key]
    cleaned: dict[str, Any] = {}
    for spec in specs:
        value = values.get(spec.key)
        if value in (None, "", []):
            if spec.required:
                errors.append(FieldError(f"custom.{spec.key}", "required"))
            continue
        field = f"custom.{spec.key}"
        if spec.kind == "text":
            if not isinstance(value, str) or len(value) > 500:
                errors.append(FieldError(field, "invalid"))
            else:
                cleaned[spec.key] = value.strip()
        elif spec.kind == "number":
            try:
                number = Decimal(str(value))
                if not number.is_finite() or isinstance(value, bool):
                    raise InvalidOperation
                cleaned[spec.key] = str(number)
            except (InvalidOperation, ValueError):
                errors.append(FieldError(field, "invalid_number"))
        elif spec.kind == "date":
            try:
                cleaned[spec.key] = date.fromisoformat(str(value)).isoformat()
            except ValueError:
                errors.append(FieldError(field, "invalid_date"))
        elif spec.kind == "select":
            if value not in spec.options:
                errors.append(FieldError(field, "invalid_choice"))
            else:
                cleaned[spec.key] = value
        elif spec.kind == "checkbox":
            if not isinstance(value, bool):
                errors.append(FieldError(field, "invalid"))
            elif value:
                cleaned[spec.key] = True
            elif spec.required:
                errors.append(FieldError(field, "required"))
    return cleaned, errors
