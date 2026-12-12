"""Agreements (FR-COM-05; rules L-8, L-9, L-10, SOD-1, SOD-5) and change orders (FR-COM-06)."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import IntegrityError, transaction

from contexts.approvals.application import engine as approvals
from contexts.crm.application import companies as crm_companies
from contexts.crm.application import opportunities as crm_opportunities
from contexts.crm.application import settings as crm_settings
from contexts.finance.application import setup as finance
from contexts.iam import directory
from contexts.iam.policy import Actor, can, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.pricing import LineInput, half_up, price_line, total
from ..domain.states import AGREEMENT_TYPES, ROLLOVER_RULES, UNITS
from ..infrastructure.models import (
    Agreement,
    AgreementLine,
    AgreementVersion,
    BillingItem,
    ChangeOrder,
    ChangeOrderLine,
    Proposal,
    ProposalLine,
    Service,
)
from . import catalogue
from .proposals import _price_lines, invalid

READ = "commercial.contracts:read"
DRAFT = "commercial.contracts:draft"
APPROVE = "commercial.contracts:approve"
CO_READ = "commercial.change_orders:read"
CO_MANAGE = "commercial.change_orders:manage"
AGREEMENT_REQUEST = "agreement"
CHANGE_ORDER_REQUEST = "change_order"


# views -------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AgreementLineView:
    service_id: uuid.UUID | None
    description_en: str
    description_ar: str
    unit: str
    quantity: Decimal
    unit_price_minor: int
    discount_bp: int
    tax_code_id: uuid.UUID | None
    tax_bp: int
    total_minor: int
    allowance: bool


@dataclass(frozen=True)
class BillingView:
    due_date: date
    description: str
    amount_minor: int


@dataclass(frozen=True)
class VersionView:
    number: int
    status: str
    start_date: date
    end_date: date | None
    auto_renew: bool
    renewal_notice_days: int
    payment_terms_days: int
    terms_en: str
    terms_ar: str
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    retainer_fee_minor: int | None
    rollover_rule: str
    rollover_cap: Decimal | None
    overage_rate_minor: int | None
    change_order_id: uuid.UUID | None
    approved_by_name: str
    lines: list[AgreementLineView]
    billing: list[BillingView]


@dataclass(frozen=True)
class AgreementView:
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    legal_entity_id: uuid.UUID
    opportunity_id: uuid.UUID | None
    proposal_id: uuid.UUID | None
    kind: str
    currency: str
    status: str
    current_version: int
    owner_name: str
    versions: list[VersionView]
    lock: int
    can_edit: bool
    can_approve: bool
    can_activate: bool
    can_change: bool


def _version_view(v: AgreementVersion, people: Mapping[uuid.UUID, Any]) -> VersionView:
    approver = people.get(v.approved_by_id) if v.approved_by_id else None
    return VersionView(
        v.number, v.status, v.start_date, v.end_date, v.auto_renew, v.renewal_notice_days, v.payment_terms_days,
        v.terms_en, v.terms_ar, v.gross_minor, v.discount_minor, v.tax_minor, v.total_minor, v.retainer_fee_minor,
        v.rollover_rule, v.rollover_cap, v.overage_rate_minor, v.change_order_id, approver.name if approver else "",
        [AgreementLineView(li.service_id, li.description_en, li.description_ar, li.unit, li.quantity,
                           li.unit_price_minor,
                           li.discount_bp, li.tax_code_id, li.tax_bp, li.total_minor, li.allowance)
         for li in v.lines.order_by("position", "id")],
        [BillingView(b.due_date, b.description, b.amount_minor) for b in v.billing.order_by("due_date", "id")],
    )  # fmt: skip


def _view(actor: Actor, a: Agreement) -> AgreementView:
    versions = list(a.versions.order_by("-number"))
    people = directory.members([a.owner_id, *[v.approved_by_id for v in versions]])
    current = next(v for v in versions if v.number == a.current_version)
    return AgreementView(
        a.id, a.number, a.name, a.company_id, a.company.name_en, a.company.name_ar, a.legal_entity_id,
        a.opportunity_id, a.proposal_id, a.kind, a.currency, a.status, a.current_version,
        people[a.owner_id].name if a.owner_id in people else "", [_version_view(v, people) for v in versions],
        a.version_lock, can(actor, DRAFT, a) and current.status == "draft",
        can(actor, APPROVE, a) and current.status == "submitted"
        and actor.membership_id not in (current.submitted_by_id, a.created_by_id),
        can(actor, DRAFT, a) and a.status == "approved",
        can(actor, CO_MANAGE, a) and a.status in ("approved", "active"),
    )  # fmt: skip


@dataclass(frozen=True)
class AgreementRow:
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    kind: str
    currency: str
    status: str
    current_version: int
    start_date: date
    end_date: date | None
    total_minor: int
    owner_name: str


def list_agreements(actor: Actor, *, company_id: uuid.UUID | None = None, status: str = "") -> list[AgreementRow]:
    rows = Agreement.objects.filter(scope_filter(actor, READ, Agreement)).select_related("company")
    if company_id:
        rows = rows.filter(company_id=company_id)
    if status:
        rows = rows.filter(status=status)
    agreements = list(rows.order_by("-created_at")[:200])
    current = {
        v.agreement_id: v
        for v in AgreementVersion.objects.filter(agreement__in=agreements)
        if any(a.id == v.agreement_id and a.current_version == v.number for a in agreements)
    }
    people = directory.members([a.owner_id for a in agreements])
    return [
        AgreementRow(a.id, a.number, a.name, a.company_id, a.company.name_en, a.company.name_ar, a.kind, a.currency,
                     a.status, a.current_version, current[a.id].start_date, current[a.id].end_date,
                     current[a.id].total_minor, people[a.owner_id].name if a.owner_id in people else "")
        for a in agreements
    ]  # fmt: skip


def get_agreement(actor: Actor, agreement_id: uuid.UUID) -> AgreementView:
    a = (
        Agreement.objects.filter(scope_filter(actor, READ, Agreement), id=agreement_id)
        .select_related("company")
        .first()
    )
    if a is None:
        raise Problem("not_found")
    return _view(actor, a)


def _touch(a: Agreement) -> None:
    a.version_lock += 1
    a.updated_at = clock.now()
    a.save(update_fields=["status", "name", "current_version", "version_lock", "updated_at"])


def _locked(
    actor: Actor, agreement_id: uuid.UUID, permission: str = DRAFT, *, lock: int | None = None, check: bool = True
) -> tuple[Agreement, AgreementVersion]:
    a = (
        Agreement.objects.select_for_update(of=("self",))
        .filter(scope_filter(actor, READ, Agreement), id=agreement_id)
        .select_related("company")
        .first()
    )
    if a is None:
        raise Problem("not_found")
    if not can(actor, permission, a):
        raise Problem("policy.forbidden")
    if check:
        if lock is None:
            raise Problem("conflict.precondition_required")
        if lock != a.version_lock:
            raise Problem("conflict.version_mismatch", extra={"current_version": a.version_lock})
    version = AgreementVersion.objects.select_for_update().get(agreement=a, number=a.current_version)
    return a, version


# creation (L-8, L-9) ---------------------------------------------------------------------------------------------


def _ensure_won(actor: Actor, opportunity_id: uuid.UUID, *, confirm_won: bool) -> None:
    """L-9: only a won opportunity becomes an agreement. When it is still open, the user confirms marking it won
    (L-4: closing needs confirmation)."""
    opportunity = crm_opportunities.get_opportunity(actor, opportunity_id)
    if opportunity.stage.outcome == "won":
        return
    if opportunity.stage.outcome == "lost":
        raise Problem("state.invalid_transition", "A lost opportunity cannot become an agreement.")
    if not confirm_won:
        raise Problem("state.confirmation_required", "Converting marks the opportunity as won. Confirm to continue.")
    won = next(
        s for p in crm_settings.list_pipelines() if p.id == opportunity.pipeline_id for s in p.stages
        if s.outcome == "won" and not s.archived
    )  # fmt: skip
    crm_opportunities.move_stage(actor, opportunity.id, won.id, expected_version=opportunity.version, confirmed=True)


def _new_agreement(
    actor: Actor, *, company_id: uuid.UUID, legal_entity_id: uuid.UUID, opportunity_id: uuid.UUID | None,
    proposal: Proposal | None, kind: str, currency: str, name: str, owner_id: uuid.UUID,
) -> Agreement:  # fmt: skip
    if kind not in AGREEMENT_TYPES:
        raise invalid(("kind", "invalid_choice"))
    today = clock.now().date()
    agreement = Agreement(
        number=finance.next_number(legal_entity_id, "AG", today), name=name[:200], company_id=company_id,
        legal_entity_id=legal_entity_id, opportunity_id=opportunity_id, proposal=proposal, kind=kind,
        currency=currency, owner_id=owner_id, owning_unit_id=org.home_units([owner_id]).get(owner_id),
        created_by_id=actor.membership_id,
    )  # fmt: skip
    try:
        with transaction.atomic():
            agreement.save(force_insert=True)
    except IntegrityError:
        raise Problem(
            "state.invalid_transition", "An agreement already exists for this proposal or opportunity."
        ) from None
    return agreement


def _finish_conversion(actor: Actor, agreement: Agreement) -> None:
    if agreement.opportunity_id:
        crm_opportunities.freeze_for_agreement(actor, agreement.opportunity_id, agreement.id)  # L-5
    crm_companies.mark_client(actor, agreement.company_id)
    audit.record("commercial.agreement.created", "agreement", agreement.id,
                 {"number": agreement.number, "proposal_id": str(agreement.proposal_id or ""),
                  "opportunity_id": str(agreement.opportunity_id or "")}, actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("commercial.agreement_created", {"agreement_id": str(agreement.id)})


def from_proposal(actor: Actor, proposal_id: uuid.UUID, *, kind: str, confirm_won: bool) -> AgreementView:
    """L-8: only from an approved proposal the client accepted, exactly once."""
    from .proposals import READ as PROPOSAL_READ

    proposal = Proposal.objects.filter(scope_filter(actor, PROPOSAL_READ, Proposal), id=proposal_id).first()
    if proposal is None:
        raise Problem("not_found")
    if not can(actor, DRAFT, proposal):
        raise Problem("policy.forbidden")
    if proposal.status != "accepted":
        raise Problem("state.invalid_transition", "Only a proposal the client accepted becomes an agreement.")
    if Agreement.objects.filter(proposal=proposal).exists():
        raise Problem("state.invalid_transition", "This proposal has already become an agreement.")
    _ensure_won(actor, proposal.opportunity_id, confirm_won=confirm_won)
    agreement = _new_agreement(
        actor, company_id=proposal.company_id, legal_entity_id=proposal.legal_entity_id,
        opportunity_id=proposal.opportunity_id, proposal=proposal, kind=kind, currency=proposal.currency,
        name=proposal.title, owner_id=proposal.owner_id,
    )  # fmt: skip
    today = clock.now().date()
    version = AgreementVersion(
        agreement=agreement, number=1, start_date=today,
        end_date=today + timedelta(days=365) if kind == "retainer" else None,
        payment_terms_days=proposal.payment_terms_days, terms_en=proposal.terms_en, terms_ar=proposal.terms_ar,
        gross_minor=proposal.gross_minor, discount_minor=proposal.discount_minor, tax_minor=proposal.tax_minor,
        total_minor=proposal.total_minor,
    )  # fmt: skip
    version.save(force_insert=True)
    AgreementLine.objects.bulk_create([
        AgreementLine(version=version, position=li.position, service_id=li.service_id, description_en=li.description_en,
                      description_ar=li.description_ar, unit=li.unit, quantity=li.quantity,
                      unit_price_minor=li.unit_price_minor, discount_bp=li.discount_bp, tax_code_id=li.tax_code_id,
                      tax_bp=li.tax_bp, gross_minor=li.gross_minor, discount_minor=li.discount_minor,
                      tax_minor=li.tax_minor, total_minor=li.total_minor, allowance=kind == "retainer")
        for li in ProposalLine.objects.filter(proposal=proposal)
    ])  # fmt: skip
    _finish_conversion(actor, agreement)
    return get_agreement(actor, agreement.id)


def from_opportunity(actor: Actor, opportunity_id: uuid.UUID, *, kind: str, confirm_won: bool,
                     legal_entity_id: uuid.UUID | None = None) -> AgreementView:  # fmt: skip
    """L-9: a won opportunity converts once (terms are drafted on the agreement)."""
    opportunity = crm_opportunities.get_opportunity(actor, opportunity_id)
    if not can(actor, DRAFT, None):
        raise Problem("policy.forbidden")
    _ensure_won(actor, opportunity_id, confirm_won=confirm_won)
    entity = finance.active_entity(legal_entity_id)
    agreement = _new_agreement(
        actor, company_id=opportunity.company.id, legal_entity_id=entity.id, opportunity_id=opportunity.id,
        proposal=None, kind=kind, currency=opportunity.currency, name=opportunity.name,
        owner_id=opportunity.owner.id if opportunity.owner else actor.membership_id,
    )  # fmt: skip
    AgreementVersion(agreement=agreement, number=1, start_date=clock.now().date()).save(force_insert=True)
    _finish_conversion(actor, agreement)
    return get_agreement(actor, agreement.id)


# drafting and approval (L-10) --------------------------------------------------------------------------------------


def _billing(items: Sequence[Mapping[str, Any]]) -> list[BillingItem]:
    out = []
    for i, raw in enumerate(items):
        try:
            out.append(BillingItem(due_date=date.fromisoformat(str(raw["due_date"])),
                                   description=str(raw.get("description") or "")[:300],
                                   amount_minor=int(raw["amount_minor"])))  # fmt: skip
        except (KeyError, TypeError, ValueError):
            raise invalid((f"billing[{i}]", "invalid")) from None
        if out[-1].amount_minor < 0:
            raise invalid((f"billing[{i}].amount_minor", "invalid"))
    return out


def update_draft(actor: Actor, agreement_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None) -> AgreementView:
    """Edit the current version while it is a draft. Approved terms never change (L-10, SOD-5)."""
    a, v = _locked(actor, agreement_id, lock=lock)
    if v.status != "draft":
        raise Problem("state.invalid_transition", "Approved terms change only through a change order.")
    if "name" in data:
        a.name = str(data["name"] or a.name)[:200]
    for name in ("start_date", "end_date"):
        if name in data:
            try:
                setattr(v, name, date.fromisoformat(str(data[name])) if data[name] else None)
            except ValueError:
                raise invalid((name, "invalid_date")) from None
    if v.start_date is None:
        raise invalid(("start_date", "required"))
    if v.end_date and v.end_date < v.start_date:
        raise invalid(("end_date", "ends_before_start"))
    for name in ("auto_renew",):
        if name in data:
            v.auto_renew = bool(data[name])
    for name, limit in (("renewal_notice_days", 365), ("payment_terms_days", 365)):
        if name in data:
            value = int(data[name])
            if not 0 <= value <= limit:
                raise invalid((name, "invalid"))
            setattr(v, name, value)
    for name in ("terms_en", "terms_ar"):
        if name in data:
            setattr(v, name, str(data[name] or "")[:20_000])
    if a.kind == "retainer":
        if "retainer_fee_minor" in data:
            v.retainer_fee_minor = int(data["retainer_fee_minor"]) if data["retainer_fee_minor"] is not None else None
        if "rollover_rule" in data:
            if data["rollover_rule"] not in ROLLOVER_RULES:
                raise invalid(("rollover_rule", "invalid_choice"))
            v.rollover_rule = data["rollover_rule"]
        if "rollover_cap" in data:
            try:
                v.rollover_cap = Decimal(str(data["rollover_cap"])) if data["rollover_cap"] not in (None, "") else None
            except InvalidOperation:
                raise invalid(("rollover_cap", "invalid")) from None
        if "overage_rate_minor" in data:
            v.overage_rate_minor = int(data["overage_rate_minor"]) if data["overage_rate_minor"] is not None else None
        if v.rollover_rule == "cap" and v.rollover_cap is None:
            raise invalid(("rollover_cap", "required"))
    if "lines" in data:
        priced = _price_lines(data["lines"], currency=a.currency, company_id=a.company_id,
                              legal_entity_id=a.legal_entity_id, on=v.start_date)  # fmt: skip
        AgreementLine.objects.filter(version=v).delete()
        rows, totals = [], []
        for i, li in enumerate(priced):
            t = price_line(LineInput(li.quantity, li.unit_price_minor, li.discount_bp, li.tax_bp))
            totals.append(t)
            rows.append(AgreementLine(
                version=v, position=i, service=li.service,
                description_en=str(li.raw.get("description_en") or (li.service.name_en if li.service else ""))[:500],
                description_ar=str(li.raw.get("description_ar") or (li.service.name_ar if li.service else ""))[:500],
                unit=str(li.raw.get("unit") or (li.service.unit if li.service else "item")), quantity=li.quantity,
                unit_price_minor=li.unit_price_minor, discount_bp=li.discount_bp, tax_code_id=li.tax_code_id,
                tax_bp=li.tax_bp, gross_minor=t.gross_minor, discount_minor=t.discount_minor, tax_minor=t.tax_minor,
                total_minor=t.total_minor, allowance=bool(li.raw.get("allowance", a.kind == "retainer")),
            ))  # fmt: skip
        AgreementLine.objects.bulk_create(rows)
        doc = total(totals, [li.tax_bp for li in priced])
        v.gross_minor, v.discount_minor, v.tax_minor, v.total_minor = (
            doc.gross_minor,
            doc.discount_minor,
            doc.tax_minor,
            doc.total_minor,
        )
    if "billing" in data:
        BillingItem.objects.filter(version=v).delete()
        items = _billing(data["billing"])
        for item in items:
            item.version = v
        BillingItem.objects.bulk_create(items)
    v.save()
    _touch(a)
    audit.record("commercial.agreement.updated", "agreement", a.id,
                 {"version": v.number, "fields": sorted(data), "total_minor": v.total_minor},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_agreement(actor, a.id)


def submit(actor: Actor, agreement_id: uuid.UUID, *, lock: int | None) -> AgreementView:
    a, v = _locked(actor, agreement_id, lock=lock)
    if v.status != "draft":
        raise Problem("state.invalid_transition", "Only a draft can be submitted.")
    errors = []
    if a.kind in ("fixed", "retainer") and not v.lines.exists():
        errors.append(("lines", "lines_required"))
    if a.kind == "retainer" and not v.retainer_fee_minor:
        errors.append(("retainer_fee_minor", "required"))
    billed = sum(b.amount_minor for b in v.billing.all())
    if a.kind == "fixed" and billed != v.total_minor:
        errors.append(("billing", "billing_mismatch"))  # a fixed fee is billed exactly once in full
    if errors:
        raise invalid(*errors)
    v.status, v.submitted_by_id = "submitted", actor.membership_id
    v.save(update_fields=["status", "submitted_by"])
    if a.status == "draft":
        a.status = "submitted"
    _touch(a)
    approvals.submit(  # L-10: routed by the approvals engine (S1.2), bound to this version of the agreement
        AGREEMENT_REQUEST, a.id, version=a.version_lock, requester=actor.membership_id,
        summary=f"{a.number}: {a.name} (version {v.number})", summary_ar=f"{a.number}: {a.name} (الإصدار {v.number})",
        attributes={"total_minor": v.total_minor},
        excluded=[a.created_by_id],
    )  # fmt: skip
    audit.record("commercial.agreement.submitted", "agreement", a.id, {"version": v.number}, actor_id=actor.identity_id)
    return get_agreement(actor, a.id)


def review(actor: Actor, agreement_id: uuid.UUID, *, decision: str, comment: str, lock: int | None) -> AgreementView:
    """L-10: approval required, never by the person who submitted or created it (SOD-1). Approval freezes the terms."""
    if decision not in ("approve", "return"):
        raise invalid(("decision", "invalid_choice"))
    a, v = _locked(actor, agreement_id, APPROVE, lock=lock)
    if v.status != "submitted":
        raise Problem("state.invalid_transition", "Only a submitted agreement can be reviewed.")
    approvals.decide_subject(actor, AGREEMENT_REQUEST, a.id, decision=decision, comment=comment)
    return get_agreement(actor, a.id)


def apply_review(actor: Actor, agreement_id: uuid.UUID, decision: str, comment: str) -> None:
    """The engine's final outcome for an agreement approval: approval freezes the terms (L-10)."""
    a = Agreement.objects.select_for_update().get(id=agreement_id)
    v = AgreementVersion.objects.select_for_update().get(agreement=a, number=a.current_version)
    if v.status != "submitted":
        raise Problem("state.invalid_transition", "Only a submitted agreement can be reviewed.")
    if decision == "approve":
        v.status, v.approved_by_id, v.approved_at = "approved", actor.membership_id, clock.now()
        if a.status == "submitted":
            a.status = "approved"
    else:
        v.status = "draft"
        if a.status == "submitted":
            a.status = "draft"
    v.save()
    _touch(a)
    audit.record(f"commercial.agreement.{'approved' if decision == 'approve' else 'returned'}", "agreement", a.id,
                 {"version": v.number, "comment": comment[:5000]}, actor_id=actor.identity_id)  # fmt: skip


def activate(actor: Actor, agreement_id: uuid.UUID, *, lock: int | None) -> AgreementView:
    a, v = _locked(actor, agreement_id, lock=lock)
    if a.status != "approved" or v.status != "approved":
        raise Problem("state.invalid_transition", "Only an approved agreement can be activated.")
    a.status = "active"
    _touch(a)
    audit.record("commercial.agreement.activated", "agreement", a.id, {}, actor_id=actor.identity_id)
    outbox.emit("commercial.agreement_activated", {"agreement_id": str(a.id)})
    return get_agreement(actor, a.id)


@dataclass(frozen=True)
class RenewalDue:
    """An active agreement whose end falls within its notice period, for the renewal automation (FR-AUT-01)."""

    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID
    owner_id: uuid.UUID
    end_date: date
    auto_renew: bool


def renewals_due(today: date) -> list[RenewalDue]:
    """Active agreements ending between today and the end of their notice period (ended ones are past reminding)."""
    due = []
    for a in Agreement.objects.filter(status="active").order_by("number"):
        v = AgreementVersion.objects.filter(agreement=a, number=a.current_version).first()
        if v and v.end_date and today <= v.end_date <= today + timedelta(days=v.renewal_notice_days):
            due.append(RenewalDue(a.id, a.number, a.name, a.company_id, a.owner_id, v.end_date, v.auto_renew))
    return due


# change orders (FR-COM-06; workflow 2.2) -------------------------------------------------------------------------


@dataclass(frozen=True)
class ChangeLineView:
    service_id: uuid.UUID | None
    description_en: str
    description_ar: str
    unit: str
    quantity_delta: Decimal
    unit_price_minor: int
    amount_minor: int
    allowance: bool


@dataclass(frozen=True)
class ChangeOrderView:
    id: uuid.UUID
    agreement_id: uuid.UUID
    number: str
    base_version: int
    title: str
    reason: str
    status: str
    delta_total_minor: int
    billing_date: date | None
    review_comment: str
    decided_by_name: str
    applied_version: int | None
    lock: int
    lines: list[ChangeLineView] = field(default_factory=list)
    can_edit: bool = False
    can_approve: bool = False


def _co_view(actor: Actor, co: ChangeOrder) -> ChangeOrderView:
    lines = [
        ChangeLineView(li.service_id, li.description_en, li.description_ar, li.unit, li.quantity_delta,
                       li.unit_price_minor, half_up(li.quantity_delta * li.unit_price_minor), li.allowance)
        for li in co.lines.all()
    ]  # fmt: skip
    return ChangeOrderView(
        co.id, co.agreement_id, co.number, co.base_version, co.title, co.reason, co.status, co.delta_total_minor,
        co.billing_date, co.review_comment, co.decided_by_name, co.applied_version, co.version_lock, lines,
        can(actor, CO_MANAGE, co) and co.status == "draft",
        can(actor, APPROVE, co) and co.status == "submitted" and co.author_id != actor.membership_id,
    )  # fmt: skip


def list_change_orders(actor: Actor, agreement_id: uuid.UUID) -> list[ChangeOrderView]:
    rows = ChangeOrder.objects.filter(scope_filter(actor, CO_READ, ChangeOrder), agreement_id=agreement_id)
    return [_co_view(actor, co) for co in rows.order_by("-created_at")]


def get_change_order(actor: Actor, change_order_id: uuid.UUID) -> ChangeOrderView:
    co = ChangeOrder.objects.filter(scope_filter(actor, CO_READ, ChangeOrder), id=change_order_id).first()
    if co is None:
        raise Problem("not_found")
    return _co_view(actor, co)


def _co_locked(
    actor: Actor, change_order_id: uuid.UUID, permission: str = CO_MANAGE, *, lock: int | None
) -> ChangeOrder:
    co = (
        ChangeOrder.objects.select_for_update(of=("self",))
        .filter(scope_filter(actor, CO_READ, ChangeOrder), id=change_order_id)
        .select_related("agreement", "agreement__company", "agreement__legal_entity")
        .first()
    )
    if co is None:
        raise Problem("not_found")
    if not can(actor, permission, co):
        raise Problem("policy.forbidden")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != co.version_lock:
        raise Problem("conflict.version_mismatch", extra={"current_version": co.version_lock})
    return co


def create_change_order(actor: Actor, agreement_id: uuid.UUID, *, title: str, reason: str) -> ChangeOrderView:
    a = Agreement.objects.filter(scope_filter(actor, CO_READ, Agreement), id=agreement_id).first()
    if a is None:
        raise Problem("not_found")
    if not can(actor, CO_MANAGE, a):
        raise Problem("policy.forbidden")
    if a.status not in ("approved", "active"):
        raise Problem("state.invalid_transition", "Change orders apply to approved or active agreements.")
    if not title.strip():
        raise invalid(("title", "required"))
    co = ChangeOrder(
        agreement=a, number=finance.next_number(a.legal_entity_id, "CO", clock.now().date()),
        base_version=a.current_version, title=title.strip()[:200], reason=reason.strip()[:5000],
        author_id=actor.membership_id,
    )  # fmt: skip
    co.save(force_insert=True)
    audit.record("commercial.change_order.created", "change_order", co.id, {"agreement_id": str(a.id)},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_change_order(actor, co.id)


def set_change_lines(
    actor: Actor, change_order_id: uuid.UUID, lines: Sequence[Mapping[str, Any]], *, billing_date: date | None,
    lock: int | None,
) -> ChangeOrderView:  # fmt: skip
    co = _co_locked(actor, change_order_id, lock=lock)
    if co.status != "draft":
        raise Problem("state.invalid_transition", "Only a draft change order can be edited.")
    rows, delta = [], 0
    services = {
        s.id: s for s in Service.objects.filter(id__in=[li.get("service_id") for li in lines if li.get("service_id")])
    }
    for i, raw in enumerate(lines):
        try:
            quantity = Decimal(str(raw["quantity_delta"]))
        except (KeyError, InvalidOperation):
            raise invalid((f"lines[{i}].quantity_delta", "invalid_quantity")) from None
        service = services.get(uuid.UUID(str(raw["service_id"]))) if raw.get("service_id") else None
        price = raw.get("unit_price_minor")
        if price is None and service is not None:
            price = catalogue.price_for(service.id, co.agreement.currency, co.agreement.company_id, clock.now().date())
        unit = str(raw.get("unit") or (service.unit if service else ""))
        if price is None or int(price) < 0 or quantity == 0 or unit not in UNITS:
            raise invalid((f"lines[{i}]", "invalid"))
        delta += half_up(quantity * int(price))
        rows.append(ChangeOrderLine(
            change_order=co, service=service, unit=unit, quantity_delta=quantity, unit_price_minor=int(price),
            description_en=str(raw.get("description_en") or (service.name_en if service else ""))[:500],
            description_ar=str(raw.get("description_ar") or (service.name_ar if service else ""))[:500],
            tax_code_id=uuid.UUID(str(raw["tax_code_id"])) if raw.get("tax_code_id") else None,
            allowance=bool(raw.get("allowance", co.agreement.kind == "retainer")),
        ))  # fmt: skip
    ChangeOrderLine.objects.filter(change_order=co).delete()
    ChangeOrderLine.objects.bulk_create(rows)
    co.delta_total_minor, co.billing_date = delta, billing_date
    co.version_lock += 1
    co.save()
    audit.record("commercial.change_order.lines_set", "change_order", co.id,
                 {"lines": len(rows), "delta_total_minor": delta}, actor_id=actor.identity_id)  # fmt: skip
    return get_change_order(actor, co.id)


def submit_change_order(actor: Actor, change_order_id: uuid.UUID, *, lock: int | None) -> ChangeOrderView:
    co = _co_locked(actor, change_order_id, lock=lock)
    if co.status != "draft":
        raise Problem("state.invalid_transition", "Only a draft change order can be submitted.")
    if not co.lines.exists():
        raise invalid(("lines", "lines_required"))
    co.status = "submitted"
    co.version_lock += 1
    co.save()
    approvals.submit(  # internal approval (workflow 2.2) through the approvals engine
        CHANGE_ORDER_REQUEST, co.id, version=co.version_lock, requester=actor.membership_id,
        summary=f"{co.number}: {co.title}", attributes={"delta_total_minor": co.delta_total_minor},
        excluded=[co.author_id],
    )  # fmt: skip
    audit.record("commercial.change_order.submitted", "change_order", co.id, {}, actor_id=actor.identity_id)
    return get_change_order(actor, co.id)


def review_change_order(
    actor: Actor, change_order_id: uuid.UUID, *, decision: str, comment: str, lock: int | None
) -> ChangeOrderView:
    """Internal approval (workflow 2.2) by someone other than the author (SOD-1)."""
    if decision not in ("approve", "reject"):
        raise invalid(("decision", "invalid_choice"))
    co = _co_locked(actor, change_order_id, APPROVE, lock=lock)
    if co.status != "submitted":
        raise Problem("state.invalid_transition", "Only a submitted change order can be reviewed.")
    approvals.decide_subject(actor, CHANGE_ORDER_REQUEST, co.id, decision=decision, comment=comment)
    return get_change_order(actor, co.id)


def apply_change_review(actor: Actor, change_order_id: uuid.UUID, decision: str, comment: str) -> None:
    """The engine's final outcome for a change order's internal approval."""
    co = ChangeOrder.objects.select_for_update().get(id=change_order_id)
    if co.status != "submitted":
        raise Problem("state.invalid_transition", "Only a submitted change order can be reviewed.")
    co.status = "approved" if decision == "approve" else "rejected"
    co.approved_by_id = actor.membership_id if decision == "approve" else None
    co.review_comment = comment[:5000]
    co.version_lock += 1
    co.save()
    audit.record(f"commercial.change_order.{co.status}", "change_order", co.id, {"comment": co.review_comment},
                 actor_id=actor.identity_id)  # fmt: skip


def send_change_order(
    actor: Actor, change_order_id: uuid.UUID, *, email: str, language: str, lock: int | None
) -> tuple[ChangeOrderView, str]:
    from . import acceptance

    co = _co_locked(actor, change_order_id, lock=lock)
    if co.status not in ("approved", "sent"):
        raise Problem("state.invalid_transition", "Only an internally approved change order can be sent.")
    token = acceptance.issue(target_type="change_order", target_id=co.id, email=email,
                             until=clock.now().date() + timedelta(days=30))  # fmt: skip
    co.status = "sent"
    co.version_lock += 1
    co.save()
    acceptance.email_link(email=email, token=token, kind="change_order", number=co.number, title=co.title,
                          language=language)  # fmt: skip
    audit.record("commercial.change_order.sent", "change_order", co.id, {"email": email}, actor_id=actor.identity_id)
    return get_change_order(actor, co.id), token


def record_change_decision(co: ChangeOrder, *, accepted: bool, name: str) -> None:
    if co.status != "sent":
        raise Problem("state.invalid_transition", "This change can no longer be decided.")
    co.status = "client_approved" if accepted else "declined"
    co.decided_by_name = name.strip()[:200]
    co.version_lock += 1
    co.save()
    audit.record(f"commercial.change_order.{co.status}", "change_order", co.id, {"by": co.decided_by_name})


def _reduce(items: list[BillingItem], amount: int) -> list[BillingItem]:
    """A smaller fixed fee shortens its schedule from the end. What was already invoiced is corrected by a credit
    note first."""
    for item in reversed(items):
        if item.billed_ref is None:
            cut = min(amount, item.amount_minor)
            item.amount_minor -= cut
            amount -= cut
    if amount:
        raise invalid(("lines", "already_invoiced"))
    return [i for i in items if i.amount_minor or i.billed_ref]


def apply_change_order(actor: Actor, change_order_id: uuid.UUID, *, lock: int | None) -> AgreementView:
    """Applying creates a new agreement version from the current one plus the change (SOD-5); history is kept."""
    co = _co_locked(actor, change_order_id, lock=lock)
    if co.status != "client_approved":
        raise Problem("state.invalid_transition", "Only a change the client approved can be applied.")
    a = Agreement.objects.select_for_update().get(id=co.agreement_id)
    if a.current_version != co.base_version:
        raise Problem("conflict.version_mismatch", "The agreement changed since this change order was drafted.")
    base = AgreementVersion.objects.get(agreement=a, number=a.current_version)
    lines = {(li.service_id, li.unit_price_minor, li.allowance): li for li in base.lines.all()}
    merged: list[dict[str, Any]] = [
        {"service_id": li.service_id, "description_en": li.description_en, "description_ar": li.description_ar,
         "unit": li.unit, "quantity": li.quantity, "unit_price_minor": li.unit_price_minor,
         "discount_bp": li.discount_bp, "tax_code_id": li.tax_code_id, "allowance": li.allowance}
        for li in lines.values()
    ]  # fmt: skip
    for change in co.lines.all():
        key = (change.service_id, change.unit_price_minor, change.allowance)
        existing = next((m for m in merged if (m["service_id"], m["unit_price_minor"], m["allowance"]) == key), None)
        if existing is not None:
            existing["quantity"] += change.quantity_delta
        else:
            merged.append({"service_id": change.service_id, "description_en": change.description_en,
                           "description_ar": change.description_ar, "unit": change.unit,
                           "quantity": change.quantity_delta, "unit_price_minor": change.unit_price_minor,
                           "discount_bp": 0, "tax_code_id": change.tax_code_id,
                           "allowance": change.allowance})  # fmt: skip
    if any(m["quantity"] < 0 for m in merged):
        raise invalid(("lines", "quantity_below_zero"))
    merged = [m for m in merged if m["quantity"] > 0]
    new = AgreementVersion.objects.get(id=base.id)
    new.pk, new.id, new.number, new.status = None, uuid.uuid4(), base.number + 1, "approved"
    new.change_order, new.approved_by_id, new.approved_at = co, co.approved_by_id, clock.now()
    new.created_at = clock.now()
    new.save(force_insert=True)
    rows, totals = [], []
    for i, m in enumerate(merged):
        tax_bp = finance.tax_rate(m["tax_code_id"], a.legal_entity_id, new.start_date) if m["tax_code_id"] else 0
        t = price_line(LineInput(Decimal(m["quantity"]), m["unit_price_minor"], m["discount_bp"], tax_bp))
        totals.append((t, tax_bp))
        rows.append(AgreementLine(version=new, position=i, service_id=m["service_id"],
                                  description_en=m["description_en"],
                                  description_ar=m["description_ar"], unit=m["unit"], quantity=m["quantity"],
                                  unit_price_minor=m["unit_price_minor"], discount_bp=m["discount_bp"],
                                  tax_code_id=m["tax_code_id"], tax_bp=tax_bp, gross_minor=t.gross_minor,
                                  discount_minor=t.discount_minor, tax_minor=t.tax_minor, total_minor=t.total_minor,
                                  allowance=m["allowance"]))  # fmt: skip
    AgreementLine.objects.bulk_create(rows)
    doc = total([t for t, _ in totals], [r for _, r in totals])
    new.gross_minor, new.discount_minor, new.tax_minor, new.total_minor = (
        doc.gross_minor,
        doc.discount_minor,
        doc.tax_minor,
        doc.total_minor,
    )
    new.save()
    items = [BillingItem(version=new, due_date=b.due_date, description=b.description, amount_minor=b.amount_minor,
                         billed_ref=b.billed_ref) for b in base.billing.order_by("due_date", "id")]  # fmt: skip
    # Billing items include tax, so a change is billed as what it does to the agreement's total.
    extra = new.total_minor - base.total_minor
    if extra > 0 and a.kind in ("fixed", "retainer"):
        items.append(BillingItem(version=new, due_date=co.billing_date or clock.now().date(),
                                 description=f"{co.number}: {co.title}"[:300], amount_minor=extra))  # fmt: skip
    elif extra < 0 and a.kind == "fixed":
        items = _reduce(items, -extra)
    BillingItem.objects.bulk_create(items)
    base.status = "superseded"
    base.save(update_fields=["status"])
    a.current_version = new.number
    _touch(a)
    co.status, co.applied_version = "applied", new.number
    co.version_lock += 1
    co.save()
    audit.record("commercial.change_order.applied", "agreement", a.id,
                 {"change_order_id": str(co.id), "version": new.number, "delta_total_minor": co.delta_total_minor},
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("commercial.agreement_changed", {"agreement_id": str(a.id), "version": new.number})
    return get_agreement(actor, a.id)


def status_of(agreement_id: uuid.UUID) -> tuple[str, uuid.UUID] | None:
    """For delivery's L-11 check: the agreement's status and client (None when unknown in this organization)."""
    row = Agreement.objects.filter(id=agreement_id).values_list("status", "company_id").first()
    return (row[0], row[1]) if row else None


def currency_of(agreement_id: uuid.UUID) -> str | None:
    """For time entries' rate snapshot: the agreement's currency."""
    value: str | None = Agreement.objects.filter(id=agreement_id).values_list("currency", flat=True).first()
    return value
