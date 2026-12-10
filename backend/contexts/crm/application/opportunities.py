"""Opportunities (FR-CRM-03; rules L-2, L-4, L-5) and the pipeline board."""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from django.db import models

from contexts.iam.policy import Actor, can, can_annotation, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.pagination import InvalidCursor, keyset_page
from kernel.problems import Problem

from ..domain.normalize import search_key
from ..domain.pipeline import RuleError, check_close, check_frozen, clean_opportunity
from ..domain.records import FieldError
from ..infrastructure.models import Company, Contact, Opportunity, Pipeline, Stage
from ..policies import PIPELINE_MANAGE, PIPELINE_READ, READ
from . import settings
from .common import Member, check_version, invalid, members, plain
from .companies import UNSET, Name, check_assignment, default_assignment, stamp

FIELDS = ("name", "value_minor", "currency", "expected_close", "services", "competitors", "notes")
BOARD_PER_STAGE = 50


@dataclass(frozen=True)
class Ref:
    id: uuid.UUID
    name: Name


@dataclass(frozen=True)
class StageRef:
    id: uuid.UUID
    name: Name
    outcome: str
    probability: int


@dataclass(frozen=True)
class OpportunityView:
    id: uuid.UUID
    name: str
    company: Ref
    contact_id: uuid.UUID | None
    pipeline_id: uuid.UUID
    stage: StageRef
    probability: int
    value_minor: int
    currency: str
    expected_close: date | None
    actual_close: date | None
    lost_reason: str
    services: list[str]
    competitors: str
    notes: str
    custom: dict[str, Any]
    owner: Member | None
    lead_id: uuid.UUID | None
    frozen: bool
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


def _annotated(actor: Actor) -> Any:
    return (
        Opportunity.objects.filter(scope_filter(actor, PIPELINE_READ, Opportunity))
        .select_related("company", "stage")
        .annotate(can_edit=can_annotation(actor, PIPELINE_MANAGE, Opportunity))
    )


def _views(rows: list[Opportunity]) -> list[OpportunityView]:
    people = members(o.owner_id for o in rows)
    return [
        OpportunityView(
            id=o.id, name=o.name, company=Ref(o.company.id, Name(o.company.name_en, o.company.name_ar)),
            contact_id=o.contact_id, pipeline_id=o.pipeline_id,
            stage=StageRef(o.stage.id, Name(o.stage.name_en, o.stage.name_ar), o.stage.outcome, o.stage.probability),
            probability=o.probability, value_minor=o.value_minor, currency=o.currency,
            expected_close=o.expected_close, actual_close=o.actual_close, lost_reason=o.lost_reason,
            services=list(o.services), competitors=o.competitors, notes=o.notes, custom=dict(o.custom),
            owner=people.get(o.owner_id), lead_id=o.lead_id, frozen=o.converted_at is not None, version=o.version,
            created_at=o.created_at, updated_at=o.updated_at, can_edit=bool(getattr(o, "can_edit", False)),
        )
        for o in rows
    ]  # fmt: skip


def filtered(
    actor: Actor, *, q: str = "", pipeline_id: uuid.UUID | None = None, stage_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None, outcome: str = "",
) -> Any:  # fmt: skip
    queryset = _annotated(actor)
    if q.strip():
        queryset = queryset.filter(search_text__contains=search_key(q))
    for column, value in (("pipeline_id", pipeline_id), ("stage_id", stage_id), ("company_id", company_id)):
        if value is not None:
            queryset = queryset.filter(**{column: value})
    if outcome:
        queryset = queryset.filter(stage__outcome=outcome)
    return queryset


@dataclass(frozen=True)
class OpenValue:
    currency: str
    value_minor: int
    weighted_minor: int  # value times the opportunity's probability


def open_values(actor: Actor) -> list[OpenValue]:
    """The open pipeline one can see, by currency: what it is worth, and weighted by each deal's probability."""
    rows = (
        Opportunity.objects.filter(scope_filter(actor, PIPELINE_READ, Opportunity), stage__outcome="open")
        .order_by()
        .values_list("currency", "value_minor", "probability")
    )
    sums: dict[str, list[int]] = {}
    for currency, value, probability in rows:
        found = sums.setdefault(currency, [0, 0])
        found[0] += value
        found[1] += value * probability
    return [OpenValue(c, v, (w + 50) // 100) for c, (v, w) in sorted(sums.items())]


def list_opportunities(
    actor: Actor, *, cursor: str | None = None, limit: int = 50, **filters: Any
) -> tuple[list[OpportunityView], str | None]:
    try:
        page = keyset_page(filtered(actor, **filters), cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc
    return _views(page.items), page.next_cursor


def get_opportunity(actor: Actor, opportunity_id: uuid.UUID) -> OpportunityView:
    row = _annotated(actor).filter(id=opportunity_id).first()
    if row is None:
        raise Problem("not_found")
    return _views([row])[0]


@dataclass(frozen=True)
class BoardColumn:
    stage: StageRef
    count: int
    total_minor: dict[str, int]  # per currency: never summed across currencies
    cards: list[OpportunityView]


def board(actor: Actor, pipeline_id: uuid.UUID | None, *, q: str = "") -> tuple[uuid.UUID, list[BoardColumn]]:
    """The pipeline board: every active stage with its first cards, its count and its value per currency."""
    settings.ensure_defaults()
    pipeline = _pipeline(pipeline_id)
    stages = list(Stage.objects.filter(pipeline=pipeline, archived_at__isnull=True).order_by("position"))
    base = filtered(actor, q=q, pipeline_id=pipeline.id)
    totals: dict[uuid.UUID, dict[str, int]] = {}
    counts: dict[uuid.UUID, int] = {}
    for row in base.values("stage_id", "currency").annotate(n=models.Count("id"), total=models.Sum("value_minor")):
        totals.setdefault(row["stage_id"], {})[row["currency"]] = int(row["total"] or 0)
        counts[row["stage_id"]] = counts.get(row["stage_id"], 0) + row["n"]
    columns = []
    for stage in stages:
        rows = list(base.filter(stage=stage).order_by("-updated_at", "-id")[:BOARD_PER_STAGE])
        columns.append(
            BoardColumn(
                StageRef(stage.id, Name(stage.name_en, stage.name_ar), stage.outcome, stage.probability),
                counts.get(stage.id, 0), totals.get(stage.id, {}), _views(rows),
            )
        )  # fmt: skip
    return pipeline.id, columns


def _pipeline(pipeline_id: uuid.UUID | None) -> Pipeline:
    queryset = Pipeline.objects.filter(archived_at__isnull=True)
    pipeline = queryset.filter(id=pipeline_id).first() if pipeline_id else queryset.filter(is_default=True).first()
    if pipeline is None:
        pipeline = queryset.order_by("position").first()
    if pipeline is None:
        raise invalid([FieldError("pipeline_id", "invalid_choice")])
    return pipeline


def _readable_company(actor: Actor, company_id: uuid.UUID) -> Company:
    company = Company.objects.filter(
        scope_filter(actor, READ, Company), id=company_id, archived_at__isnull=True
    ).first()
    if company is None:
        raise Problem("not_found")
    return company


def _contact(company: Company, contact_id: uuid.UUID | None) -> uuid.UUID | None:
    if contact_id is None:
        return None
    if not Contact.objects.filter(id=contact_id, company=company).exists():
        raise invalid([FieldError("contact_id", "contact_of_another_company")])
    return contact_id


def create_opportunity(
    actor: Actor, fields: Mapping[str, object], *, company_id: uuid.UUID, contact_id: uuid.UUID | None = None,
    pipeline_id: uuid.UUID | None = None, stage_id: uuid.UUID | None = None, owner_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None, custom: Mapping[str, Any] | None = None,
) -> OpportunityView:  # fmt: skip
    settings.ensure_defaults()
    company = _readable_company(actor, company_id)
    data, errors = clean_opportunity(fields)
    if errors or data is None:
        raise invalid(errors)
    pipeline = _pipeline(pipeline_id)
    stage = (
        Stage.objects.filter(pipeline=pipeline, id=stage_id, archived_at__isnull=True).first()
        if stage_id
        else Stage.objects.filter(pipeline=pipeline, outcome="open", archived_at__isnull=True)
        .order_by("position")
        .first()
    )
    if stage is None or stage.outcome != "open":
        raise invalid([FieldError("stage_id", "open_stage_required")])  # new opportunities start open
    default_owner, _ = default_assignment(actor)
    owner = owner_id or default_owner
    check_assignment(actor, owner != default_owner, owner, False)
    now = clock.now()
    opportunity = Opportunity(
        company=company, contact_id=_contact(company, contact_id), pipeline=pipeline, stage=stage,
        probability=stage.probability, owner_id=owner, lead_id=lead_id, created_by_id=actor.membership_id,
        created_at=now, updated_at=now, search_text=data.search_text,
        custom=settings.custom_values("opportunities", {}, custom),
    )  # fmt: skip
    for name in FIELDS:
        setattr(opportunity, name, getattr(data, name))
    stamp(opportunity)
    opportunity.save(force_insert=True)
    if not can(actor, PIPELINE_MANAGE, opportunity):
        raise Problem("policy.forbidden", "The owner is outside your teams.")  # L-2
    audit.record(
        "crm.opportunity.created", "opportunity", opportunity.id,
        plain({"name": opportunity.name, "company_id": company.id, "value_minor": opportunity.value_minor,
               "currency": opportunity.currency, "owner_id": owner}),
        actor_id=actor.identity_id,
    )  # fmt: skip
    outbox.emit("crm.opportunity_created", {"opportunity_id": str(opportunity.id)})
    return get_opportunity(actor, opportunity.id)


def _locked(actor: Actor, opportunity_id: uuid.UUID) -> Opportunity:
    row = (
        Opportunity.objects.select_for_update(of=("self",))
        .filter(scope_filter(actor, PIPELINE_READ, Opportunity), id=opportunity_id)
        .select_related("stage")
        .first()
    )
    if row is None:
        raise Problem("not_found")
    if not can(actor, PIPELINE_MANAGE, row):
        raise Problem("policy.forbidden")
    return row


def update_opportunity(
    actor: Actor, opportunity_id: uuid.UUID, changes: Mapping[str, object], *, expected_version: int | None,
    company_id: uuid.UUID | None = UNSET, contact_id: uuid.UUID | None = UNSET, owner_id: uuid.UUID | None = UNSET,
    custom: Mapping[str, Any] | None = None,
) -> OpportunityView:  # fmt: skip
    """Edit the non-state fields. Stage changes go through `move_stage` (L-4)."""
    row = _locked(actor, opportunity_id)
    check_version(row.version, expected_version)
    before: dict[str, Any] = {f: getattr(row, f) for f in (*FIELDS, "company_id", "contact_id", "owner_id")}
    requested = dict(changes)
    if company_id is not UNSET and company_id is not None:
        requested["company_id"] = company_id
    if row.converted_at is not None:
        try:
            check_frozen(requested, {**before, "stage_id": row.stage_id})  # L-5
        except RuleError:
            raise Problem("state.invalid_transition", "A converted opportunity keeps its client and value.") from None
    data, errors = clean_opportunity({f: before[f] for f in FIELDS} | dict(changes))
    if errors or data is None:
        raise invalid(errors)
    for name in FIELDS:
        setattr(row, name, getattr(data, name))
    row.search_text = data.search_text
    if company_id is not UNSET and company_id is not None and company_id != row.company_id:
        row.company = _readable_company(actor, company_id)
        row.contact_id = None
    if contact_id is not UNSET:
        row.contact_id = _contact(row.company, contact_id)
    new_owner = row.owner_id if owner_id is UNSET or owner_id is None else owner_id
    check_assignment(actor, new_owner != row.owner_id, new_owner, False)
    if new_owner != row.owner_id:
        row.owner_id = new_owner
        stamp(row)
    if custom is not None:
        row.custom = settings.custom_values("opportunities", row.custom, custom)
    after = {f: getattr(row, f) for f in before}
    diff = {f: [str(before[f]), str(after[f])] for f in before if before[f] != after[f]}
    if not diff and custom is None:
        return get_opportunity(actor, row.id)
    row.version += 1
    row.updated_at = clock.now()
    row.save()
    if not can(actor, PIPELINE_MANAGE, row):
        raise Problem("policy.forbidden", "The owner is outside your teams.")
    audit.record("crm.opportunity.updated", "opportunity", row.id, plain(diff), actor_id=actor.identity_id)
    return get_opportunity(actor, row.id)


def move_stage(
    actor: Actor, opportunity_id: uuid.UUID, stage_id: uuid.UUID, *, expected_version: int | None,
    confirmed: bool = False, lost_reason: str = "",
) -> OpportunityView:  # fmt: skip
    """L-4: closing (won or lost) needs confirmation, lost needs a reason; probability follows the stage, the close
    date is stamped, and the owner's team at that moment is credited for reporting. Reopening clears them."""
    row = _locked(actor, opportunity_id)
    check_version(row.version, expected_version)
    if row.converted_at is not None:
        raise Problem("state.invalid_transition", "A converted opportunity keeps its stage.")  # L-5
    stage = Stage.objects.filter(pipeline_id=row.pipeline_id, id=stage_id, archived_at__isnull=True).first()
    if stage is None:
        raise invalid([FieldError("stage_id", "invalid_choice")])
    if stage.id == row.stage_id:
        return get_opportunity(actor, row.id)
    try:
        check_close(stage.outcome, confirmed=confirmed, lost_reason=lost_reason)
    except RuleError as exc:
        if str(exc) == "confirmation_required":
            raise Problem("state.confirmation_required", "Confirm closing the opportunity.") from None
        raise invalid([FieldError("lost_reason", "required")]) from None
    previous = row.stage
    row.stage, row.probability = stage, stage.probability
    if stage.outcome == "open":
        row.actual_close, row.closed_unit_id, row.closed_owner_id, row.lost_reason = None, None, None, ""
    else:
        row.actual_close = clock.now().date()
        row.closed_unit_id = org.home_units([row.owner_id]).get(row.owner_id)
        row.closed_owner_id = row.owner_id
        row.lost_reason = lost_reason.strip() if stage.outcome == "lost" else ""
    row.version += 1
    row.updated_at = clock.now()
    row.save()
    audit.record(
        "crm.opportunity.stage_changed", "opportunity", row.id,
        {"from": previous.name_en, "to": stage.name_en, "outcome": stage.outcome, "lost_reason": row.lost_reason},
        actor_id=actor.identity_id,
    )  # fmt: skip
    if stage.outcome != "open":
        outbox.emit(f"crm.opportunity_{stage.outcome}", {"opportunity_id": str(row.id)})
    return get_opportunity(actor, row.id)


def freeze_for_agreement(actor: Actor, opportunity_id: uuid.UUID, agreement_ref: uuid.UUID) -> None:
    """L-5: called by the commercial module (S1.4) when an agreement is created from a won opportunity."""
    row = _locked(actor, opportunity_id)
    if row.stage.outcome != "won":
        raise Problem("state.invalid_transition", "Only a won opportunity becomes an agreement.")
    if row.converted_at is not None:
        raise Problem("state.invalid_transition", "This opportunity has already been converted.")
    row.agreement_ref, row.converted_at = agreement_ref, clock.now()
    row.save(update_fields=["agreement_ref", "converted_at"])
    audit.record("crm.opportunity.converted", "opportunity", row.id, {"agreement_ref": str(agreement_ref)},
                 actor_id=actor.identity_id)  # fmt: skip


# planning (S1.6b) ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DealRef:
    id: uuid.UUID
    name: str
    company_id: uuid.UUID
    outcome: str  # the stage's: open, won or lost


def deal_refs(actor: Actor, ids: Iterable[uuid.UUID] | None = None) -> dict[uuid.UUID, DealRef]:
    """Deals the actor may see: the given ones, or (for choosing) all that are not lost."""
    rows = Opportunity.objects.filter(scope_filter(actor, PIPELINE_READ, Opportunity)).select_related("stage")
    rows = rows.filter(id__in=set(ids)) if ids is not None else rows.exclude(stage__outcome="lost").order_by("name")
    return {o.id: DealRef(o.id, o.name, o.company_id, o.stage.outcome) for o in rows}


@dataclass(frozen=True)
class StageValue:
    stage_id: uuid.UUID
    name_en: str
    name_ar: str
    position: int
    currency: str
    count: int
    value_minor: int
    weighted_minor: int


def open_by_stage(actor: Actor) -> list[StageValue]:
    """The open pipeline one can see, by stage and currency (the sales home's chart)."""
    rows = (
        Opportunity.objects.filter(scope_filter(actor, PIPELINE_READ, Opportunity), stage__outcome="open")
        .order_by()
        .values_list("stage_id", "stage__name_en", "stage__name_ar", "stage__position", "currency", "value_minor",
                     "probability")
    )  # fmt: skip
    sums: dict[tuple[uuid.UUID, str], list[Any]] = {}
    for stage, name_en, name_ar, position, currency, value, probability in rows:
        found = sums.setdefault((stage, currency), [name_en, name_ar, position, 0, 0, 0])
        found[3] += 1
        found[4] += value
        found[5] += value * probability
    return sorted(
        (StageValue(stage, n_en, n_ar, pos, currency, n, v, (w + 50) // 100)
         for (stage, currency), (n_en, n_ar, pos, n, v, w) in sums.items()),
        key=lambda s: (s.position, s.name_en, s.currency),
    )  # fmt: skip


def past_close(actor: Actor, today: date) -> int:
    """Open deals one can see whose expected close date has passed: each needs a new date or an outcome."""
    return Opportunity.objects.filter(
        scope_filter(actor, PIPELINE_READ, Opportunity), stage__outcome="open", expected_close__lt=today
    ).count()


@dataclass(frozen=True)
class StaleDeal:
    """An open deal that needs its owner, for the stale-deal automation (FR-AUT-01)."""

    id: uuid.UUID
    name: str
    company_id: uuid.UUID
    owner_id: uuid.UUID
    expected_close: date | None
    last_touched: date  # the last change to the deal, or the last activity logged or done on it


def stale_deals(today: date, quiet_days: int) -> list[StaleDeal]:
    """Open deals past their expected close date, or untouched for `quiet_days` or more."""
    rows = Opportunity.objects.filter(stage__outcome="open").annotate(
        logged=models.Max("activities__created_at"), done=models.Max("activities__done_at")
    )
    out = []
    for o in rows.order_by("created_at"):
        touched = max(t for t in (o.updated_at, o.logged, o.done) if t is not None).date()
        if (o.expected_close and o.expected_close < today) or (today - touched).days >= quiet_days:
            out.append(StaleDeal(o.id, o.name, o.company_id, o.owner_id, o.expected_close, touched))
    return out
