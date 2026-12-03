"""Service catalogue, rate cards and cost rates (FR-COM-01, FR-COM-02)."""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Q

from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.states import UNITS
from ..infrastructure.models import CostRate, JobRole, RateCard, RateCardLine, Service, ServiceEffort

CURRENCY = re.compile(r"^[A-Z]{3}$")
COST_READ = "finance.cost:read"
COST_MANAGE = "finance.cost:manage"


def invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


def _names(data: Mapping[str, Any]) -> tuple[str, str]:
    en, ar = str(data.get("name_en") or "").strip()[:200], str(data.get("name_ar") or "").strip()[:200]
    if not (en or ar):
        raise invalid(("name_en", "name_required"))
    return en, ar


def can_see_cost(actor: Actor) -> bool:
    """`COST` (USER_ROLES §3): the permission and the class, both."""
    return bool(actor.scopes(COST_READ)) and "COST" in actor.classes


# job roles ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class JobRoleView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    archived: bool


def list_job_roles() -> list[JobRoleView]:
    return [
        JobRoleView(r.id, r.name_en, r.name_ar, r.archived_at is not None) for r in JobRole.objects.order_by("name_en")
    ]


def save_job_role(actor: Actor, role_id: uuid.UUID | None, data: Mapping[str, Any]) -> JobRoleView:
    en, ar = _names(data)
    role = JobRole() if role_id is None else JobRole.objects.filter(id=role_id).first()
    if role is None:
        raise Problem("not_found")
    role.name_en, role.name_ar = en, ar
    if data.get("archived") is not None:
        role.archived_at = (role.archived_at or clock.now()) if data["archived"] else None
    role.save()
    audit.record("commercial.job_role.saved", "job_role", role.id, {"name_en": en}, actor_id=actor.identity_id)
    return JobRoleView(role.id, role.name_en, role.name_ar, role.archived_at is not None)


# services ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class EffortView:
    job_role_id: uuid.UUID
    minutes_per_unit: int


@dataclass(frozen=True)
class ServiceView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    description_en: str
    description_ar: str
    category: str
    unit: str
    default_deliverables: list[str]
    effort: list[EffortView]
    archived: bool


def list_services(q: str = "") -> list[ServiceView]:
    services = Service.objects.order_by("category", "name_en", "id")
    if q.strip():
        services = services.filter(Q(name_en__icontains=q.strip()) | Q(name_ar__icontains=q.strip()))
    effort = list(ServiceEffort.objects.filter(service__in=services))
    return [
        ServiceView(
            s.id, s.name_en, s.name_ar, s.description_en, s.description_ar, s.category, s.unit,
            list(s.default_deliverables),
            [EffortView(e.job_role_id, e.minutes_per_unit) for e in effort if e.service_id == s.id],
            s.archived_at is not None,
        )
        for s in services
    ]  # fmt: skip


def save_service(actor: Actor, service_id: uuid.UUID | None, data: Mapping[str, Any]) -> ServiceView:
    en, ar = _names(data)
    unit = str(data.get("unit") or "")
    if unit not in UNITS:
        raise invalid(("unit", "invalid_choice"))
    effort: Sequence[Mapping[str, Any]] = data.get("effort") or []
    try:
        lines = {uuid.UUID(str(e["job_role_id"])): int(e["minutes_per_unit"]) for e in effort}
    except (KeyError, TypeError, ValueError):
        raise invalid(("effort", "invalid")) from None
    if any(m <= 0 for m in lines.values()) or len(lines) != len(effort):
        raise invalid(("effort", "invalid"))
    if JobRole.objects.filter(id__in=lines).count() != len(lines):
        raise invalid(("effort", "unknown_job_role"))
    service = Service() if service_id is None else Service.objects.select_for_update().filter(id=service_id).first()
    if service is None:
        raise Problem("not_found")
    service.name_en, service.name_ar, service.unit = en, ar, unit
    service.description_en = str(data.get("description_en") or "")[:5000]
    service.description_ar = str(data.get("description_ar") or "")[:5000]
    service.category = str(data.get("category") or "")[:100]
    service.default_deliverables = [str(d)[:200] for d in (data.get("default_deliverables") or [])][:30]
    if data.get("archived") is not None:
        service.archived_at = (service.archived_at or clock.now()) if data["archived"] else None
    service.save()
    ServiceEffort.objects.filter(service=service).delete()
    ServiceEffort.objects.bulk_create(
        [ServiceEffort(service=service, job_role_id=r, minutes_per_unit=m) for r, m in lines.items()]
    )
    audit.record("commercial.service.saved", "service", service.id, {"name_en": en, "unit": unit},
                 actor_id=actor.identity_id)  # fmt: skip
    return next(s for s in list_services() if s.id == service.id)


# rate cards ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RateLineView:
    service_id: uuid.UUID | None
    job_role_id: uuid.UUID | None
    price_minor: int


@dataclass(frozen=True)
class RateCardView:
    id: uuid.UUID
    name: str
    currency: str
    company_id: uuid.UUID | None
    valid_from: date
    valid_to: date | None
    archived: bool
    lines: list[RateLineView] = field(default_factory=list)


def list_rate_cards() -> list[RateCardView]:
    cards = list(RateCard.objects.order_by("currency", "company_id", "-valid_from"))
    lines = list(RateCardLine.objects.filter(rate_card__in=cards))
    return [
        RateCardView(
            c.id, c.name, c.currency, c.company_id, c.valid_from, c.valid_to, c.archived_at is not None,
            [RateLineView(li.service_id, li.job_role_id, li.price_minor) for li in lines if li.rate_card_id == c.id],
        )
        for c in cards
    ]  # fmt: skip


def save_rate_card(actor: Actor, card_id: uuid.UUID | None, data: Mapping[str, Any]) -> RateCardView:
    """One active rate card per currency and scope (organization, or one client) at any date (DOMAIN_MODEL)."""
    currency = str(data.get("currency") or "").upper()
    if not CURRENCY.match(currency):
        raise invalid(("currency", "invalid_currency"))
    try:
        valid_from = date.fromisoformat(str(data["valid_from"]))
        valid_to = date.fromisoformat(str(data["valid_to"])) if data.get("valid_to") else None
    except (KeyError, ValueError):
        raise invalid(("valid_from", "invalid_date")) from None
    if valid_to is not None and valid_to < valid_from:
        raise invalid(("valid_to", "ends_before_start"))
    company_id = uuid.UUID(str(data["company_id"])) if data.get("company_id") else None
    raw_lines: Sequence[Mapping[str, Any]] = data.get("lines") or []
    try:
        lines = [
            RateLineView(
                uuid.UUID(str(li["service_id"])) if li.get("service_id") else None,
                uuid.UUID(str(li["job_role_id"])) if li.get("job_role_id") else None,
                int(li["price_minor"]),
            )
            for li in raw_lines
        ]
    except (KeyError, TypeError, ValueError):
        raise invalid(("lines", "invalid")) from None
    if any((li.service_id is None) == (li.job_role_id is None) or li.price_minor < 0 for li in lines):
        raise invalid(("lines", "invalid"))
    card = RateCard() if card_id is None else RateCard.objects.select_for_update().filter(id=card_id).first()
    if card is None:
        raise Problem("not_found")
    archived = bool(data.get("archived"))
    if not archived:
        overlapping = RateCard.objects.filter(_for_company(company_id), currency=currency, archived_at__isnull=True)
        overlapping = overlapping.exclude(id=card.id).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=valid_from))
        if valid_to is not None:
            overlapping = overlapping.filter(valid_from__lte=valid_to)
        if overlapping.exists():
            raise invalid(("valid_from", "overlapping_rate_card"))
    card.name = str(data.get("name") or f"{currency} {valid_from.isoformat()}")[:120]
    card.currency, card.company_id, card.valid_from, card.valid_to = currency, company_id, valid_from, valid_to
    card.archived_at = (card.archived_at or clock.now()) if archived else None
    try:
        with transaction.atomic():
            card.save()
            RateCardLine.objects.filter(rate_card=card).delete()
            RateCardLine.objects.bulk_create(
                [RateCardLine(rate_card=card, service_id=li.service_id, job_role_id=li.job_role_id,
                              price_minor=li.price_minor) for li in lines]
            )  # fmt: skip
    except IntegrityError:
        raise invalid(("lines", "invalid")) from None
    audit.record("commercial.rate_card.saved", "rate_card", card.id,
                 {"currency": currency, "company_id": str(company_id or ""), "lines": len(lines)},
                 actor_id=actor.identity_id)  # fmt: skip
    return next(c for c in list_rate_cards() if c.id == card.id)


def _for_company(company_id: uuid.UUID | None) -> Q:
    """A client's own rate cards, or (None) the organization's."""
    return Q(company_id=company_id) if company_id else Q(company_id__isnull=True)


def price_for(service_id: uuid.UUID, currency: str, company_id: uuid.UUID | None, on: date) -> int | None:
    """The sell price of a service: the client's own rate card first, then the organization's."""
    for scope in ([company_id] if company_id else []) + [None]:
        card = (
            RateCard.objects.filter(
                _for_company(scope), currency=currency, archived_at__isnull=True, valid_from__lte=on
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on))
            .first()
        )
        if card is None:
            continue
        line = RateCardLine.objects.filter(rate_card=card, service_id=service_id).first()
        if line is not None:
            return line.price_minor
    return None


def role_price_for(job_role_id: uuid.UUID, currency: str, company_id: uuid.UUID | None, on: date) -> int | None:
    """The hourly sell price of a job role (time and materials): the client's own rate card first, then the
    organization's."""
    for scope in ([company_id] if company_id else []) + [None]:
        card = (
            RateCard.objects.filter(
                _for_company(scope), currency=currency, archived_at__isnull=True, valid_from__lte=on
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on))
            .first()
        )
        if card is None:
            continue
        line = RateCardLine.objects.filter(rate_card=card, job_role_id=job_role_id).first()
        if line is not None:
            return line.price_minor
    return None


# cost rates (COST) -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class CostRateView:
    id: uuid.UUID
    job_role_id: uuid.UUID
    currency: str
    cost_minor: int
    valid_from: date


def list_cost_rates(actor: Actor) -> list[CostRateView]:
    if not can_see_cost(actor):
        raise Problem("policy.class_required")
    return [
        CostRateView(c.id, c.job_role_id, c.currency, c.cost_minor, c.valid_from)
        for c in CostRate.objects.order_by("job_role_id", "currency", "-valid_from")
    ]


def save_cost_rate(actor: Actor, data: Mapping[str, Any]) -> CostRateView:
    if "COST" not in actor.classes:
        raise Problem("policy.class_required")
    currency = str(data.get("currency") or "").upper()
    try:
        job_role_id = uuid.UUID(str(data["job_role_id"]))
        valid_from = date.fromisoformat(str(data["valid_from"]))
        cost_minor = int(data["cost_minor"])
    except (KeyError, TypeError, ValueError):
        raise invalid(("cost_minor", "invalid")) from None
    if not CURRENCY.match(currency) or cost_minor < 0:
        raise invalid(("currency", "invalid_currency"))
    if not JobRole.objects.filter(id=job_role_id).exists():
        raise invalid(("job_role_id", "unknown_job_role"))
    rate, _ = CostRate.objects.update_or_create(
        job_role_id=job_role_id, currency=currency, valid_from=valid_from, defaults={"cost_minor": cost_minor}
    )
    audit.record("commercial.cost_rate.saved", "cost_rate", rate.id, {"job_role_id": str(job_role_id),
                 "currency": currency, "valid_from": valid_from.isoformat()}, actor_id=actor.identity_id)  # fmt: skip
    return CostRateView(rate.id, rate.job_role_id, rate.currency, rate.cost_minor, rate.valid_from)


def hourly_costs(currency: str, on: date) -> dict[uuid.UUID, int]:
    """Cost per hour by job role on a date (the latest rate that started on or before it)."""
    rates: dict[uuid.UUID, tuple[date, int]] = {}
    for c in CostRate.objects.filter(currency=currency, valid_from__lte=on):
        if c.job_role_id not in rates or c.valid_from > rates[c.job_role_id][0]:
            rates[c.job_role_id] = (c.valid_from, c.cost_minor)
    return {k: v[1] for k, v in rates.items()}
