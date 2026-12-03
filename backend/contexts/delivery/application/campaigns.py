"""Campaigns (minimal, S1.5a; D-10). A client campaign with flight dates and the client's media budget, kept apart
from agency fees (L-16). D-10: an active campaign past its end date needs a reason to stay active. Channels,
metrics and results reporting come with the client-results slice."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from contexts.iam.policy import Actor, can, scope_filter
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.rules import RuleError, check_campaign
from ..infrastructure.models import Campaign
from ..policies import PROJECTS_MANAGE, PROJECTS_READ
from .projects import invalid

CURRENCY_LENGTH = 3


@dataclass(frozen=True)
class CampaignView:
    id: uuid.UUID
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    project_id: uuid.UUID | None
    name: str
    channels: list[str]
    objective: str
    start_date: date
    end_date: date
    status: str
    extension_reason: str
    media_budget_minor: int
    currency: str
    version: int
    overdue: bool  # active past its end date


def _view(c: Campaign) -> CampaignView:
    today = clock.now().date()
    return CampaignView(c.id, c.company_id, c.company.name_en, c.company.name_ar, c.project_id, c.name, c.channels,
                        c.objective, c.start_date, c.end_date, c.status, c.extension_reason, c.media_budget_minor,
                        c.currency, c.version, c.status == "active" and c.end_date < today)  # fmt: skip


def _readable(actor: Actor) -> Any:
    return Campaign.objects.filter(scope_filter(actor, PROJECTS_READ, Campaign)).select_related("company")


def list_campaigns(actor: Actor, *, company_id: uuid.UUID | None = None) -> list[CampaignView]:
    rows = _readable(actor)
    if company_id:
        rows = rows.filter(company_id=company_id)
    return [_view(c) for c in rows.order_by("-start_date")[:300]]


def _apply(c: Campaign, data: Mapping[str, Any]) -> None:
    if "name" in data:
        c.name = str(data["name"] or "").strip()[:200]
    if not c.name:
        raise invalid(("name", "required"))
    if "objective" in data:
        c.objective = str(data["objective"] or "")[:300]
    if "channels" in data:
        c.channels = [str(x)[:60] for x in (data["channels"] or [])][:20]
    for name in ("start_date", "end_date"):
        if name in data:
            try:
                setattr(c, name, date.fromisoformat(str(data[name])))
            except ValueError:
                raise invalid((name, "invalid_date")) from None
    if c.end_date < c.start_date:
        raise invalid(("end_date", "ends_before_start"))
    if "media_budget_minor" in data:
        amount = int(data["media_budget_minor"] or 0)
        if amount < 0:
            raise invalid(("media_budget_minor", "invalid_amount"))
        c.media_budget_minor = amount
    if "currency" in data:
        currency = str(data["currency"] or "").upper()
        if len(currency) != CURRENCY_LENGTH or not currency.isalpha():
            raise invalid(("currency", "invalid_currency"))
        c.currency = currency
    if "extension_reason" in data:
        c.extension_reason = str(data["extension_reason"] or "")[:2000]
    if "status" in data:
        c.status = str(data["status"])
    try:
        check_campaign(c.status, c.end_date, clock.now().date(), c.extension_reason)  # D-10
    except RuleError as exc:
        field = "extension_reason" if str(exc) == "extension_reason_required" else "status"
        raise invalid((field, str(exc))) from None


def create_campaign(actor: Actor, data: Mapping[str, Any]) -> CampaignView:
    from contexts.crm.application import companies as crm

    try:
        company_id = uuid.UUID(str(data["company_id"]))
    except (KeyError, ValueError):
        raise invalid(("company_id", "required")) from None
    crm.get_company(actor, company_id)  # 404 when outside the actor's reach
    project_id = None
    if data.get("project_id"):
        from .projects import _readable as projects

        project = projects(actor).filter(id=data["project_id"], company_id=company_id).first()
        if project is None:
            raise invalid(("project_id", "invalid_choice"))
        project_id = project.id
    try:
        start, end = date.fromisoformat(str(data["start_date"])), date.fromisoformat(str(data["end_date"]))
    except (KeyError, ValueError):
        raise invalid(("start_date", "invalid_date")) from None
    c = Campaign(company_id=company_id, project_id=project_id, start_date=start, end_date=end)
    _apply(c, {k: v for k, v in data.items() if k not in ("start_date", "end_date")})
    c.save(force_insert=True)
    audit.record("delivery.campaign.created", "campaign", c.id, {"company_id": str(company_id)},
                 actor_id=actor.identity_id)  # fmt: skip
    return _view(Campaign.objects.select_related("company").get(id=c.id))


def update_campaign(actor: Actor, campaign_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None) -> CampaignView:
    c = _readable(actor).select_for_update(of=("self",)).filter(id=campaign_id).first()
    if c is None:
        raise Problem("not_found")
    if not can(actor, PROJECTS_MANAGE, c):
        raise Problem("policy.forbidden")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != c.version:
        raise Problem("conflict.version_mismatch", extra={"current_version": c.version})
    _apply(c, data)
    c.version += 1
    c.save()
    audit.record("delivery.campaign.updated", "campaign", c.id, {"fields": sorted(data), "status": c.status},
                 actor_id=actor.identity_id)  # fmt: skip
    return _view(Campaign.objects.select_related("company").get(id=c.id))
