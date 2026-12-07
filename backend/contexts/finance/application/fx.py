"""Exchange rates (FR-FIN-07, N-7): entered by finance with their source, and used as of a day."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from contexts.iam.policy import Actor
from kernel import audit
from kernel.problems import Problem

from ..domain.fx import MAX_RATE, convert, minor_digits
from ..infrastructure.models import FxRate
from .setup import CURRENCY

__all__ = ["FxView", "add_rate", "convert", "list_rates", "minor_digits", "rate_for"]


@dataclass(frozen=True)
class FxView:
    id: uuid.UUID
    currency: str
    base_currency: str
    rate: Decimal
    date: date
    source: str


def _view(r: FxRate) -> FxView:
    return FxView(r.id, r.currency, r.base_currency, r.rate.normalize(), r.date, r.source)


def list_rates(currency: str = "") -> list[FxView]:
    rows = FxRate.objects.order_by("-date", "currency", "-created_at", "-id")
    return [_view(r) for r in (rows.filter(currency=currency) if currency else rows)[:200]]


def add_rate(actor: Actor, data: Mapping[str, Any]) -> FxView:
    currency, base = str(data["currency"]).upper(), str(data["base_currency"]).upper()
    rate, source = Decimal(data["rate"]), str(data["source"]).strip()
    errors = []
    if not CURRENCY.match(currency):
        errors.append(("currency", "invalid_currency"))
    if not CURRENCY.match(base) or base == currency:
        errors.append(("base_currency", "invalid_currency"))
    if not Decimal("0.00000001") <= rate <= MAX_RATE:
        errors.append(("rate", "invalid_fx_rate"))
    if not source:
        errors.append(("source", "required"))
    if errors:
        raise Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in errors])
    row = FxRate(currency=currency, base_currency=base, rate=rate, date=data["date"], source=source[:120],
                 created_by_id=actor.membership_id)  # fmt: skip
    row.save(force_insert=True)
    row.refresh_from_db()
    audit.record("finance.fx_rate.added", "fx_rate", row.id,
                 {"pair": f"{currency}/{base}", "rate": str(row.rate), "date": row.date.isoformat(), "source": source},
                 actor_id=actor.identity_id)  # fmt: skip
    return _view(row)


def rate_for(currency: str, base_currency: str, on: date) -> FxView | None:
    """The latest rate on or before a day."""
    rows = FxRate.objects.filter(currency=currency, base_currency=base_currency, date__lte=on)
    row = rows.order_by("-date", "-created_at", "-id").first()
    return _view(row) if row else None
