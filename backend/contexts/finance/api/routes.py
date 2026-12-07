"""Legal entities and tax codes (S1.4 foundation). Lists are readable by commercial and finance users."""

import uuid
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from typing import Any

from django.http import HttpRequest
from ninja import Field, Router, Schema
from ninja.responses import Status

from contexts.iam import policy
from contexts.iam.policy import Actor

from ..application import fx, setup

router = Router(tags=["finance"])
SETTINGS = "finance.settings:manage"


class EntityOut(Schema):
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


class EntityIn(Schema):
    name_en: str = ""
    name_ar: str = ""
    country: str = ""
    base_currency: str = ""
    tax_registration: str = ""
    address: str = ""
    prefix: str = ""
    is_default: bool = False
    archived: bool | None = None


class RateSchema(Schema):
    rate_bp: int
    valid_from: date


class TaxCodeOut(Schema):
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    code: str
    name_en: str
    name_ar: str
    rates: list[RateSchema]
    current_rate_bp: int | None
    archived: bool


class TaxCodeIn(Schema):
    legal_entity_id: uuid.UUID | None = None
    code: str = ""
    name_en: str = ""
    name_ar: str = ""
    rates: list[RateSchema] = Field(default_factory=list, max_length=50)
    archived: bool | None = None


def _reader(actor: Actor) -> bool:
    return any(
        actor.scopes(p)
        for p in ("commercial.proposals:read", "commercial.contracts:read", "finance.invoices:read", "catalogue:read")
    )


@router.get("/finance/legal-entities", response=list[EntityOut])
@policy.member()
def list_entities(request: HttpRequest) -> list[EntityOut]:
    if not _reader(policy.current_actor(request)) and not policy.current_actor(request).scopes(SETTINGS):
        return []
    return [EntityOut.model_validate(asdict(e)) for e in setup.list_entities()]


@router.post("/finance/legal-entities", response={201: EntityOut})
@policy.permission(SETTINGS)
def create_entity(request: HttpRequest, payload: EntityIn) -> Status[EntityOut]:
    view = setup.save_entity(policy.current_actor(request), None, payload.model_dump())
    return Status(201, EntityOut.model_validate(asdict(view)))


@router.patch("/finance/legal-entities/{entity_id}", response=EntityOut)
@policy.permission(SETTINGS)
def update_entity(request: HttpRequest, entity_id: uuid.UUID, payload: EntityIn) -> EntityOut:
    view = setup.save_entity(policy.current_actor(request), entity_id, payload.model_dump())
    return EntityOut.model_validate(asdict(view))


@router.get("/finance/tax-codes", response=list[TaxCodeOut])
@policy.member()
def list_tax_codes(request: HttpRequest, legal_entity_id: uuid.UUID | None = None) -> list[TaxCodeOut]:
    actor = policy.current_actor(request)
    if not _reader(actor) and not actor.scopes(SETTINGS):
        return []
    return [TaxCodeOut.model_validate(asdict(t)) for t in setup.list_tax_codes(legal_entity_id)]


def _tax_data(payload: TaxCodeIn) -> dict[str, Any]:
    data = payload.model_dump()
    data["rates"] = [{"rate_bp": r.rate_bp, "valid_from": r.valid_from.isoformat()} for r in payload.rates]
    return data


@router.post("/finance/tax-codes", response={201: TaxCodeOut})
@policy.permission(SETTINGS)
def create_tax_code(request: HttpRequest, payload: TaxCodeIn) -> Status[TaxCodeOut]:
    view = setup.save_tax_code(policy.current_actor(request), None, _tax_data(payload))
    return Status(201, TaxCodeOut.model_validate(asdict(view)))


@router.put("/finance/tax-codes/{tax_code_id}", response=TaxCodeOut)
@policy.permission(SETTINGS)
def update_tax_code(request: HttpRequest, tax_code_id: uuid.UUID, payload: TaxCodeIn) -> TaxCodeOut:
    view = setup.save_tax_code(policy.current_actor(request), tax_code_id, _tax_data(payload))
    return TaxCodeOut.model_validate(asdict(view))


# exchange rates (S1.7) ------------------------------------------------------------------------------------------


class FxRateOut(Schema):
    id: uuid.UUID
    currency: str
    base_currency: str
    rate: str
    date: date
    source: str


class FxRateIn(Schema):
    currency: str = Field(..., min_length=3, max_length=3)
    base_currency: str = Field(..., min_length=3, max_length=3)
    rate: Decimal = Field(..., max_digits=18, decimal_places=8)
    date: date
    source: str = Field(..., max_length=120)


def _fx(view: fx.FxView) -> FxRateOut:
    return FxRateOut(**{**asdict(view), "rate": f"{view.rate:f}"})


@router.get("/finance/fx-rates", response=list[FxRateOut])
@policy.permission(SETTINGS, "finance.invoices:read")
def list_fx_rates(request: HttpRequest, currency: str = "") -> list[FxRateOut]:
    return [_fx(r) for r in fx.list_rates(currency.upper())]


@router.post("/finance/fx-rates", response={201: FxRateOut})
@policy.permission(SETTINGS, "finance.invoices:draft")
def add_fx_rate(request: HttpRequest, payload: FxRateIn) -> Status[FxRateOut]:
    """Rates are added, never changed: a correction is a new rate for the same day."""
    return Status(201, _fx(fx.add_rate(policy.current_actor(request), payload.model_dump())))
