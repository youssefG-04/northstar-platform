"""Legal entities, tax codes and numbering (S1.4 foundation; `finance.settings`)."""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from django.db import IntegrityError, transaction

from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.tax import RateSpec, check_rates, rate_on
from ..infrastructure.models import LegalEntity, NumberSequence, TaxCode, TaxRate

CURRENCY = re.compile(r"^[A-Z]{3}$")
COUNTRY = re.compile(r"^[A-Z]{2}$")
PREFIX = re.compile(r"^[A-Z0-9]{1,10}$")


def _invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


@dataclass(frozen=True)
class EntityView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    country: str
    base_currency: str
    tax_registration: str
    address: str
    prefix: str
    is_default: bool
    archived: bool


def _entity_view(e: LegalEntity) -> EntityView:
    return EntityView(
        e.id, e.name_en, e.name_ar, e.country, e.base_currency, e.tax_registration, e.address, e.prefix,
        e.is_default, e.archived_at is not None,
    )  # fmt: skip


def list_entities() -> list[EntityView]:
    return [_entity_view(e) for e in LegalEntity.objects.order_by("-is_default", "name_en", "id")]


def save_entity(actor: Actor, entity_id: uuid.UUID | None, data: Mapping[str, Any]) -> EntityView:
    name_en, name_ar = str(data.get("name_en") or "").strip(), str(data.get("name_ar") or "").strip()
    country, currency = str(data.get("country") or "").upper(), str(data.get("base_currency") or "").upper()
    prefix = str(data.get("prefix") or "").upper()
    errors = []
    if not (name_en or name_ar):
        errors.append(("name_en", "name_required"))
    if not COUNTRY.match(country):
        errors.append(("country", "invalid_country"))
    if not CURRENCY.match(currency):
        errors.append(("base_currency", "invalid_currency"))
    if not PREFIX.match(prefix):
        errors.append(("prefix", "invalid_prefix"))
    if errors:
        raise _invalid(*errors)
    entity = (
        LegalEntity() if entity_id is None else LegalEntity.objects.select_for_update().filter(id=entity_id).first()
    )
    if entity is None:
        raise Problem("not_found")
    entity.name_en, entity.name_ar, entity.country, entity.base_currency, entity.prefix = (
        name_en, name_ar, country, currency, prefix,
    )  # fmt: skip
    entity.tax_registration = str(data.get("tax_registration") or "").strip()[:40]
    entity.address = str(data.get("address") or "").strip()[:2000]
    if data.get("is_default") or not LegalEntity.objects.exclude(id=entity.id).filter(is_default=True).exists():
        LegalEntity.objects.exclude(id=entity.id).filter(is_default=True).update(is_default=False)
        entity.is_default = True
    archived = data.get("archived")
    if archived is not None:
        entity.archived_at = (entity.archived_at or clock.now()) if archived else None
    try:
        with transaction.atomic():
            entity.save()
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "prefix", "code": "duplicate"}]) from None
    audit.record("finance.legal_entity.saved", "legal_entity", entity.id, {"name_en": name_en, "prefix": prefix},
                 actor_id=actor.identity_id)  # fmt: skip
    return _entity_view(entity)


def active_entity(entity_id: uuid.UUID | None) -> LegalEntity:
    """The given legal entity, or the default one; refused when archived or missing."""
    queryset = LegalEntity.objects.filter(archived_at__isnull=True)
    entity = queryset.filter(id=entity_id).first() if entity_id else queryset.filter(is_default=True).first()
    if entity is None:
        raise _invalid(("legal_entity_id", "legal_entity_required"))
    return entity


@dataclass(frozen=True)
class RateView:
    rate_bp: int
    valid_from: date


@dataclass(frozen=True)
class TaxCodeView:
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    code: str
    name_en: str
    name_ar: str
    rates: list[RateView]
    current_rate_bp: int | None
    archived: bool


def list_tax_codes(legal_entity_id: uuid.UUID | None = None) -> list[TaxCodeView]:
    codes = TaxCode.objects.order_by("code", "id")
    if legal_entity_id:
        codes = codes.filter(legal_entity_id=legal_entity_id)
    rates = list(TaxRate.objects.filter(tax_code__in=codes).order_by("valid_from"))
    today = clock.now().date()
    out = []
    for c in codes:
        mine = [RateSpec(r.rate_bp, r.valid_from) for r in rates if r.tax_code_id == c.id]
        out.append(
            TaxCodeView(
                c.id, c.legal_entity_id, c.code, c.name_en, c.name_ar,
                [RateView(r.rate_bp, r.valid_from) for r in mine], rate_on(mine, today), c.archived_at is not None,
            )
        )  # fmt: skip
    return out


def save_tax_code(actor: Actor, code_id: uuid.UUID | None, data: Mapping[str, Any]) -> TaxCodeView:
    """Create or edit a tax code with its dated rates. Rates already in force can't change (issued documents used
    them); add a new dated rate instead."""
    raw_rates: Sequence[Mapping[str, Any]] = data.get("rates") or []
    try:
        specs = [RateSpec(int(r["rate_bp"]), date.fromisoformat(str(r["valid_from"]))) for r in raw_rates]
    except (KeyError, TypeError, ValueError):
        raise _invalid(("rates", "invalid_rate")) from None
    if errors := check_rates(specs):
        raise _invalid(*[("rates", e) for e in errors])
    code = str(data.get("code") or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{1,20}", code):
        raise _invalid(("code", "invalid_code"))
    if code_id is None:
        entity = active_entity(uuid.UUID(str(data["legal_entity_id"])) if data.get("legal_entity_id") else None)
        tax = TaxCode(legal_entity=entity)
        existing: list[RateSpec] = []
    else:
        found = TaxCode.objects.select_for_update().filter(id=code_id).first()
        if found is None:
            raise Problem("not_found")
        tax = found
        existing = [RateSpec(r.rate_bp, r.valid_from) for r in TaxRate.objects.filter(tax_code=tax)]
    today = clock.now().date()
    in_force = {r for r in existing if r.valid_from <= today}
    if not in_force <= set(specs):
        raise _invalid(("rates", "past_rate_changed"))
    tax.code, tax.name_en, tax.name_ar = (
        code,
        str(data.get("name_en") or "")[:120],
        str(data.get("name_ar") or "")[:120],
    )
    archived = data.get("archived")
    if archived is not None:
        tax.archived_at = (tax.archived_at or clock.now()) if archived else None
    try:
        with transaction.atomic():
            tax.save()
            TaxRate.objects.filter(tax_code=tax, valid_from__gt=today).delete()
            TaxRate.objects.bulk_create(
                [TaxRate(tax_code=tax, rate_bp=s.rate_bp, valid_from=s.valid_from) for s in specs if s not in in_force]
            )
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "code", "code": "duplicate"}]) from None
    audit.record("finance.tax_code.saved", "tax_code", tax.id,
                 {"code": code, "rates": [[s.rate_bp, s.valid_from.isoformat()] for s in specs]},
                 actor_id=actor.identity_id)  # fmt: skip
    return next(v for v in list_tax_codes() if v.id == tax.id)


def tax_rate(tax_code_id: uuid.UUID, legal_entity_id: uuid.UUID, on: date) -> int:
    """The rate (basis points) of a tax code of this legal entity on a date; refused when unknown or inactive."""
    tax = TaxCode.objects.filter(id=tax_code_id, legal_entity_id=legal_entity_id, archived_at__isnull=True).first()
    if tax is None:
        raise _invalid(("tax_code_id", "invalid_tax_code"))
    rate = rate_on([RateSpec(r.rate_bp, r.valid_from) for r in TaxRate.objects.filter(tax_code=tax)], on)
    if rate is None:
        raise _invalid(("tax_code_id", "no_rate_on_date"))
    return rate


def tax_labels(ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str, str]]:
    return {t.id: (t.code, t.name_en, t.name_ar) for t in TaxCode.objects.filter(id__in=set(ids))}


def next_number(legal_entity_id: uuid.UUID, series: str, on: date) -> str:
    """Gap-free per legal entity, series and year: the sequence row is locked until the caller's transaction ends."""
    entity = LegalEntity.objects.get(id=legal_entity_id)
    sequence = (
        NumberSequence.objects.select_for_update()
        .filter(legal_entity_id=legal_entity_id, series=series, year=on.year)
        .first()
    )
    if sequence is None:
        try:
            with transaction.atomic():
                sequence = NumberSequence.objects.create(legal_entity_id=legal_entity_id, series=series, year=on.year)
        except IntegrityError:
            pass
        sequence = NumberSequence.objects.select_for_update().get(
            legal_entity_id=legal_entity_id, series=series, year=on.year
        )
    value = sequence.next_value
    sequence.next_value += 1
    sequence.save(update_fields=["next_value"])
    return f"{entity.prefix}-{series}-{on.year}-{value:04d}"
