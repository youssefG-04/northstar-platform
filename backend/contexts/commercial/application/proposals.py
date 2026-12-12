"""Proposals (FR-COM-03; rules L-6, L-7, L-8, SOD-1). One command is one transaction."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import IntegrityError, transaction

from contexts.approvals.application import engine as approvals
from contexts.crm.application import opportunities as crm_opportunities
from contexts.finance.application import setup as finance
from contexts.iam import directory
from contexts.iam.policy import Actor, can, can_annotation, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.pricing import LineInput, half_up, price_line, total
from ..domain.states import PROPOSAL_NEW_VERSION_FROM, UNITS, StateError, check_editable, needs_discount_approval
from ..infrastructure.models import CommercialSettings, Proposal, ProposalLine, Service, ServiceEffort
from . import catalogue

READ = "commercial.proposals:read"
DISCOUNT_REQUEST = "proposal_discount"
CREATE = "commercial.proposals:create"
APPROVE = "commercial.proposals:approve_discount"


def invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


def threshold_bp() -> int:
    settings, _ = CommercialSettings.objects.get_or_create()
    return settings.discount_threshold_bp


# views -------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LineView:
    id: uuid.UUID
    position: int
    service_id: uuid.UUID | None
    description_en: str
    description_ar: str
    unit: str
    quantity: Decimal
    unit_price_minor: int
    list_price_minor: int | None
    custom_price: bool
    discount_bp: int
    tax_code_id: uuid.UUID | None
    tax_bp: int
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int


@dataclass(frozen=True)
class ProposalView:
    id: uuid.UUID
    number: str
    version: int
    parent_id: uuid.UUID | None
    opportunity_id: uuid.UUID
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    contact_id: uuid.UUID | None
    legal_entity_id: uuid.UUID
    currency: str
    language: str
    title: str
    status: str
    issue_date: date
    valid_until: date
    terms_en: str
    terms_ar: str
    payment_terms_days: int
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    taxes: dict[str, int]
    effective_discount_bp: int
    threshold_bp: int
    needs_approval: bool
    review_comment: str
    decided_by_name: str
    decision_comment: str
    owner_name: str
    lines: list[LineView]
    margin_bp: int | None  # only for COST holders (None also when cost rates are missing)
    lock: int
    can_edit: bool
    can_approve: bool


def _line_view(li: ProposalLine) -> LineView:
    return LineView(
        li.id, li.position, li.service_id, li.description_en, li.description_ar, li.unit, li.quantity,
        li.unit_price_minor, li.list_price_minor,
        li.list_price_minor is not None and li.unit_price_minor != li.list_price_minor, li.discount_bp,
        li.tax_code_id, li.tax_bp, li.gross_minor, li.discount_minor, li.tax_minor, li.total_minor,
    )  # fmt: skip


def margin_bp(lines: Sequence[ProposalLine], currency: str, on: date) -> int | None:
    """Estimated margin from effort templates and standard cost rates (COST), or None when a rate is missing."""
    net = sum(li.gross_minor - li.discount_minor for li in lines)
    if not net:
        return None
    costs = catalogue.hourly_costs(currency, on)
    efforts = list(ServiceEffort.objects.filter(service_id__in=[li.service_id for li in lines if li.service_id]))
    cost = Decimal(0)
    for li in lines:
        for e in (e for e in efforts if e.service_id == li.service_id):
            if e.job_role_id not in costs:
                return None
            cost += li.quantity * e.minutes_per_unit / 60 * costs[e.job_role_id]
    return half_up((Decimal(net) - cost) * 10_000 / net)


def _view(actor: Actor, p: Proposal) -> ProposalView:
    lines = list(p.lines.order_by("position", "id"))
    rates = {li.tax_bp for li in lines}
    taxes = {str(rate): sum(li.tax_minor for li in lines if li.tax_bp == rate) for rate in sorted(rates) if rate}
    threshold = threshold_bp()
    owner = directory.members([p.owner_id]).get(p.owner_id)
    return ProposalView(
        p.id, p.number, p.version, p.parent_id, p.opportunity_id, p.company_id, p.company.name_en, p.company.name_ar,
        p.contact_id, p.legal_entity_id, p.currency, p.language, p.title, p.status, p.issue_date, p.valid_until,
        p.terms_en, p.terms_ar, p.payment_terms_days, p.gross_minor, p.discount_minor, p.tax_minor, p.total_minor,
        taxes, p.effective_discount_bp, threshold, needs_discount_approval(p.effective_discount_bp, threshold),
        p.review_comment, p.decided_by_name, p.decision_comment, owner.name if owner else "",
        [_line_view(li) for li in lines],
        margin_bp(lines, p.currency, p.issue_date) if catalogue.can_see_cost(actor) else None,
        p.version_lock,
        bool(getattr(p, "can_edit", can(actor, CREATE, p))) and p.status in ("draft", "returned"),
        can(actor, APPROVE, p) and p.status == "submitted" and p.author_id != actor.membership_id,
    )  # fmt: skip


def _readable(actor: Actor) -> Any:
    return (
        Proposal.objects.filter(scope_filter(actor, READ, Proposal))
        .select_related("company")
        .annotate(can_edit=can_annotation(actor, CREATE, Proposal))
    )


def list_proposals(actor: Actor, *, status: str = "", opportunity_id: uuid.UUID | None = None) -> list[ProposalView]:
    rows = _readable(actor)
    if status:
        rows = rows.filter(status=status)
    if opportunity_id:
        rows = rows.filter(opportunity_id=opportunity_id)
    return [_view(actor, p) for p in rows.order_by("-created_at")[:200]]


def get_proposal(actor: Actor, proposal_id: uuid.UUID) -> ProposalView:
    p = _readable(actor).filter(id=proposal_id).first()
    if p is None:
        raise Problem("not_found")
    return _view(actor, p)


def _locked(actor: Actor, proposal_id: uuid.UUID, permission: str = CREATE) -> Proposal:
    p = (
        Proposal.objects.select_for_update(of=("self",))
        .filter(scope_filter(actor, READ, Proposal), id=proposal_id)
        .select_related("company")
        .first()
    )
    if p is None:
        raise Problem("not_found")
    if not can(actor, permission, p):
        raise Problem("policy.forbidden")
    return p


def _check_lock(p: Proposal, expected: int | None) -> None:
    if expected is None:
        raise Problem("conflict.precondition_required")
    if expected != p.version_lock:
        raise Problem("conflict.version_mismatch", extra={"current_version": p.version_lock})


def _touch(p: Proposal) -> None:
    p.version_lock += 1
    p.updated_at = clock.now()


# create and edit ---------------------------------------------------------------------------------------------------


def create_proposal(
    actor: Actor, opportunity_id: uuid.UUID, *, title: str = "", legal_entity_id: uuid.UUID | None = None,
    language: str = "en", valid_days: int = 30,
) -> ProposalView:  # fmt: skip
    opportunity = crm_opportunities.get_opportunity(actor, opportunity_id)  # 404 when outside the actor's scope
    if opportunity.stage.outcome != "open":
        raise Problem("state.invalid_transition", "Proposals are made for open opportunities.")
    if language not in ("en", "ar"):
        raise invalid(("language", "invalid_choice"))
    entity = finance.active_entity(legal_entity_id)
    today = clock.now().date()
    with transaction.atomic():
        number = finance.next_number(entity.id, "PR", today)
    owner_id = opportunity.owner.id if opportunity.owner else actor.membership_id
    proposal = Proposal(
        number=number, opportunity_id=opportunity.id, company_id=opportunity.company.id,
        contact_id=opportunity.contact_id, legal_entity=entity, currency=opportunity.currency, language=language,
        title=(title or opportunity.name)[:200], issue_date=today, valid_until=today + timedelta(days=valid_days),
        owner_id=owner_id, owning_unit_id=org.home_units([owner_id]).get(owner_id), author_id=actor.membership_id,
    )  # fmt: skip
    proposal.save(force_insert=True)
    audit.record("commercial.proposal.created", "proposal", proposal.id,
                 {"number": number, "opportunity_id": str(opportunity.id)}, actor_id=actor.identity_id)  # fmt: skip
    return get_proposal(actor, proposal.id)


def update_proposal(actor: Actor, proposal_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None) -> ProposalView:
    p = _locked(actor, proposal_id)
    _check_lock(p, lock)
    try:
        check_editable(p.status)  # L-6
    except StateError:
        raise Problem("state.invalid_transition", "Create a new version to change a submitted proposal.") from None
    for name in ("title", "terms_en", "terms_ar"):
        if name in data:
            setattr(p, name, str(data[name] or "")[: 200 if name == "title" else 20_000])
    if "language" in data:
        if data["language"] not in ("en", "ar"):
            raise invalid(("language", "invalid_choice"))
        p.language = data["language"]
    if "valid_until" in data:
        try:
            p.valid_until = date.fromisoformat(str(data["valid_until"]))
        except ValueError:
            raise invalid(("valid_until", "invalid_date")) from None
        if p.valid_until < p.issue_date:
            raise invalid(("valid_until", "ends_before_start"))
    if "payment_terms_days" in data:
        days = int(data["payment_terms_days"])
        if not 0 <= days <= 365:
            raise invalid(("payment_terms_days", "invalid"))
        p.payment_terms_days = days
    if "contact_id" in data:
        from contexts.crm.application import contacts as crm_contacts

        contact_id = data["contact_id"]
        if contact_id and crm_contacts.get_contact(actor, uuid.UUID(str(contact_id))).company.id != p.company_id:
            raise invalid(("contact_id", "contact_of_another_company"))
        p.contact_id = uuid.UUID(str(contact_id)) if contact_id else None
    _touch(p)
    p.save()
    audit.record("commercial.proposal.updated", "proposal", p.id, {"fields": sorted(data)}, actor_id=actor.identity_id)
    return get_proposal(actor, p.id)


@dataclass(frozen=True)
class PricedLine:
    raw: Mapping[str, Any]
    service: Service | None
    quantity: Decimal
    unit_price_minor: int
    list_price_minor: int | None
    discount_bp: int
    tax_code_id: uuid.UUID | None
    tax_bp: int


def _price_lines(
    lines: Sequence[Mapping[str, Any]], *, currency: str, company_id: uuid.UUID, legal_entity_id: uuid.UUID, on: date
) -> list[PricedLine]:
    """Validate and price lines: catalogue services default to the rate-card price; tax comes from the legal
    entity's tax codes on the document date. Errors carry the line index."""
    priced: list[PricedLine] = []
    errors: list[tuple[str, str]] = []
    services = {
        s.id: s for s in Service.objects.filter(id__in=[li.get("service_id") for li in lines if li.get("service_id")])
    }
    for i, raw in enumerate(lines):
        try:
            quantity = Decimal(str(raw.get("quantity", "1")))
        except InvalidOperation:
            errors.append((f"lines[{i}].quantity", "invalid_quantity"))
            continue
        service = services.get(uuid.UUID(str(raw["service_id"]))) if raw.get("service_id") else None
        if raw.get("service_id") and (service is None or service.archived_at is not None):
            errors.append((f"lines[{i}].service_id", "unknown_service"))
            continue
        list_price = catalogue.price_for(service.id, currency, company_id, on) if service else None
        price = raw.get("unit_price_minor")
        unit_price = int(price) if price is not None else list_price
        if unit_price is None:
            errors.append((f"lines[{i}].unit_price_minor", "price_required"))
            continue
        unit = str(raw.get("unit") or (service.unit if service else ""))
        if unit not in UNITS:
            errors.append((f"lines[{i}].unit", "invalid_choice"))
        if not service and not (str(raw.get("description_en") or "") or str(raw.get("description_ar") or "")):
            errors.append((f"lines[{i}].description_en", "required"))
        tax_code_id = uuid.UUID(str(raw["tax_code_id"])) if raw.get("tax_code_id") else None
        tax_bp = 0
        if tax_code_id:
            try:
                tax_bp = finance.tax_rate(tax_code_id, legal_entity_id, on)
            except Problem:
                errors.append((f"lines[{i}].tax_code_id", "invalid_tax_code"))
        discount_bp = int(raw.get("discount_bp") or 0)
        try:
            price_line(LineInput(quantity, unit_price, discount_bp, tax_bp))
        except ValueError as exc:
            errors.append((f"lines[{i}]", str(exc)))
            continue
        priced.append(PricedLine(raw, service, quantity, unit_price, list_price, discount_bp, tax_code_id, tax_bp))
    if errors:
        raise invalid(*errors)
    return priced


@dataclass(frozen=True)
class Preview:
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    taxes: dict[str, int]
    effective_discount_bp: int
    needs_approval: bool
    lines: list[dict[str, int]]


def preview(actor: Actor, proposal_id: uuid.UUID, lines: Sequence[Mapping[str, Any]]) -> Preview:
    """Server totals for unsaved lines (S-24: totals come from the server, never only from the browser)."""
    p = get_proposal(actor, proposal_id)
    priced = _price_lines(lines, currency=p.currency, company_id=p.company_id, legal_entity_id=p.legal_entity_id,
                          on=p.issue_date)  # fmt: skip
    totals = [price_line(LineInput(li.quantity, li.unit_price_minor, li.discount_bp, li.tax_bp)) for li in priced]
    doc = total(totals, [li.tax_bp for li in priced])
    return Preview(
        doc.gross_minor, doc.discount_minor, doc.tax_minor, doc.total_minor,
        {str(k): v for k, v in sorted(doc.taxes.items())}, doc.effective_discount_bp,
        needs_discount_approval(doc.effective_discount_bp, threshold_bp()),
        [{"gross_minor": t.gross_minor, "discount_minor": t.discount_minor, "tax_minor": t.tax_minor,
          "total_minor": t.total_minor, "unit_price_minor": li.unit_price_minor}
         for t, li in zip(totals, priced, strict=True)],
    )  # fmt: skip


def set_lines(
    actor: Actor, proposal_id: uuid.UUID, lines: Sequence[Mapping[str, Any]], *, lock: int | None
) -> ProposalView:
    """Replace the lines (draft or returned only, L-6) and store server-computed totals."""
    p = _locked(actor, proposal_id)
    _check_lock(p, lock)
    try:
        check_editable(p.status)
    except StateError:
        raise Problem("state.invalid_transition", "Create a new version to change a submitted proposal.") from None
    if len(lines) > 100:
        raise invalid(("lines", "too_many_lines"))
    priced = _price_lines(lines, currency=p.currency, company_id=p.company_id, legal_entity_id=p.legal_entity_id,
                          on=p.issue_date)  # fmt: skip
    ProposalLine.objects.filter(proposal=p).delete()
    rows = []
    for i, li in enumerate(priced):
        t = price_line(LineInput(li.quantity, li.unit_price_minor, li.discount_bp, li.tax_bp))
        rows.append(ProposalLine(
            proposal=p, position=i, service=li.service,
            description_en=str(li.raw.get("description_en") or (li.service.name_en if li.service else ""))[:500],
            description_ar=str(li.raw.get("description_ar") or (li.service.name_ar if li.service else ""))[:500],
            unit=str(li.raw.get("unit") or (li.service.unit if li.service else "item")), quantity=li.quantity,
            unit_price_minor=li.unit_price_minor, list_price_minor=li.list_price_minor, discount_bp=li.discount_bp,
            tax_code_id=li.tax_code_id, tax_bp=li.tax_bp, gross_minor=t.gross_minor, discount_minor=t.discount_minor,
            tax_minor=t.tax_minor, total_minor=t.total_minor,
        ))  # fmt: skip
    ProposalLine.objects.bulk_create(rows)
    doc = total([price_line(LineInput(li.quantity, li.unit_price_minor, li.discount_bp, li.tax_bp)) for li in priced],
                [li.tax_bp for li in priced])  # fmt: skip
    p.gross_minor, p.discount_minor, p.tax_minor, p.total_minor = (
        doc.gross_minor,
        doc.discount_minor,
        doc.tax_minor,
        doc.total_minor,
    )
    p.effective_discount_bp = doc.effective_discount_bp
    _touch(p)
    p.save()
    audit.record("commercial.proposal.lines_set", "proposal", p.id, {"lines": len(rows), "total_minor": p.total_minor},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_proposal(actor, p.id)


# workflow ----------------------------------------------------------------------------------------------------------


def submit(actor: Actor, proposal_id: uuid.UUID, *, lock: int | None) -> ProposalView:
    """L-6/L-7: submitting freezes the version. Within the discount threshold it is approved at once; above it,
    someone else with the approval permission must approve."""
    p = _locked(actor, proposal_id)
    _check_lock(p, lock)
    if p.status not in ("draft", "returned"):
        raise Problem("state.invalid_transition", "Only a draft or returned proposal can be submitted.")
    if not p.lines.exists():
        raise invalid(("lines", "lines_required"))
    now = clock.now()
    p.submitted_by_id, p.submitted_at, p.review_comment = actor.membership_id, now, ""
    needs_review = needs_discount_approval(p.effective_discount_bp, threshold_bp())
    if needs_review:
        p.status = "submitted"
    else:
        p.status, p.approved_at, p.approved_by_id = "approved", now, None  # within policy: no reviewer needed
    _touch(p)
    p.save()
    if needs_review:  # L-7: the approvals engine routes it (S1.2); the request is bound to this version
        approvals.submit(
            DISCOUNT_REQUEST, p.id, version=p.version_lock, requester=actor.membership_id,
            summary=f"{p.number} v{p.version}: {p.title} ({p.effective_discount_bp / 100:g}% discount)",
            summary_ar=f"{p.number} الإصدار {p.version}: {p.title} (خصم {p.effective_discount_bp / 100:g}%)",
            attributes={"discount_bp": p.effective_discount_bp, "total_minor": p.total_minor},
            excluded=[p.author_id],
        )  # fmt: skip
    audit.record("commercial.proposal.submitted", "proposal", p.id,
                 {"status": p.status, "effective_discount_bp": p.effective_discount_bp},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_proposal(actor, p.id)


def review(actor: Actor, proposal_id: uuid.UUID, *, decision: str, comment: str, lock: int | None) -> ProposalView:
    """L-7, SOD-1: approve or return a submitted proposal. Never by its author or submitter; a comment is required."""
    if decision not in ("approve", "return"):
        raise invalid(("decision", "invalid_choice"))
    p = _locked(actor, proposal_id, APPROVE)  # the record first: another tenant's id is 404 whatever the body
    _check_lock(p, lock)
    if p.status != "submitted":
        raise Problem("state.invalid_transition", "Only a submitted proposal can be reviewed.")
    # The engine owns who may decide (SOD-1: never the submitter or the author), the comment and the version.
    approvals.decide_subject(actor, DISCOUNT_REQUEST, p.id, decision=decision, comment=comment)
    return get_proposal(actor, p.id)


def apply_review(actor: Actor, proposal_id: uuid.UUID, decision: str, comment: str) -> None:
    """The engine's final outcome for a discount approval."""
    p = Proposal.objects.select_for_update().get(id=proposal_id)
    if p.status != "submitted":
        raise Problem("state.invalid_transition", "Only a submitted proposal can be reviewed.")
    p.review_comment = comment[:5000]
    if decision == "approve":
        p.status, p.approved_by_id, p.approved_at = "approved", actor.membership_id, clock.now()
    else:
        p.status = "returned"
    _touch(p)
    p.save()
    audit.record(f"commercial.proposal.{'approved' if decision == 'approve' else 'returned'}", "proposal", p.id,
                 {"comment": p.review_comment}, actor_id=actor.identity_id)  # fmt: skip


def new_version(actor: Actor, proposal_id: uuid.UUID) -> ProposalView:
    """L-6: a submitted, approved, sent or declined proposal changes only through a new version linked to it."""
    p = _locked(actor, proposal_id)
    if p.status not in PROPOSAL_NEW_VERSION_FROM:
        raise Problem("state.invalid_transition", "This proposal cannot be revised.")
    approvals.cancel(DISCOUNT_REQUEST, p.id)  # a pending discount approval does not survive a new version
    today = clock.now().date()
    copy = Proposal.objects.get(id=p.id)
    copy.pk, copy.id = None, uuid.uuid4()
    copy.version, copy.parent_id, copy.status, copy.version_lock = p.version + 1, p.id, "draft", 1
    copy.author_id, copy.issue_date = actor.membership_id, today
    copy.valid_until = today + (p.valid_until - p.issue_date)
    for name in ("submitted_by_id", "approved_by_id", "submitted_at", "approved_at", "sent_at", "decided_at"):
        setattr(copy, name, None)
    copy.review_comment = copy.decided_by_name = copy.decision_comment = ""
    copy.created_at = copy.updated_at = clock.now()
    copy.save(force_insert=True)
    lines = list(ProposalLine.objects.filter(proposal=p))
    for li in lines:
        li.pk, li.id, li.proposal = None, uuid.uuid4(), copy
    ProposalLine.objects.bulk_create(lines)
    p.status = "superseded"
    _touch(p)
    p.save()
    audit.record("commercial.proposal.new_version", "proposal", copy.id,
                 {"parent_id": str(p.id), "version": copy.version},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_proposal(actor, copy.id)


def send(actor: Actor, proposal_id: uuid.UUID, *, email: str, lock: int | None) -> tuple[ProposalView, str]:
    """Send an approved proposal to the client: a single-use decision link, e-mailed in the document language."""
    from . import acceptance

    p = _locked(actor, proposal_id)
    _check_lock(p, lock)
    if p.status not in ("approved", "sent"):
        raise Problem("state.invalid_transition", "Only an approved proposal can be sent.")  # L-8
    token = acceptance.issue(target_type="proposal", target_id=p.id, email=email, until=p.valid_until)
    p.status, p.sent_at = "sent", clock.now()
    _touch(p)
    p.save()
    acceptance.email_link(
        email=email, token=token, kind="proposal", number=p.number, title=p.title, language=p.language
    )
    audit.record("commercial.proposal.sent", "proposal", p.id, {"email": email}, actor_id=actor.identity_id)
    return get_proposal(actor, p.id), token


def record_decision(proposal: Proposal, *, accepted: bool, name: str, comment: str) -> None:
    """Called by the acceptance link (no user session): L-8 acceptance only for a sent, still-valid proposal."""
    if proposal.status != "sent":
        raise Problem("state.invalid_transition", "This proposal can no longer be decided.")
    if accepted and proposal.valid_until < clock.now().date():
        raise Problem("state.invalid_transition", "This proposal has expired.")
    proposal.status = "accepted" if accepted else "declined"
    proposal.decided_at, proposal.decided_by_name = clock.now(), name.strip()[:200]
    proposal.decision_comment = comment.strip()[:5000]
    _touch(proposal)
    proposal.save()
    audit.record(f"commercial.proposal.{proposal.status}", "proposal", proposal.id,
                 {"by": proposal.decided_by_name, "comment": proposal.decision_comment})  # fmt: skip
    outbox.emit(f"commercial.proposal_{proposal.status}", {"proposal_id": str(proposal.id)})


def set_threshold(actor: Actor, bp: int) -> int:
    if not 0 <= bp <= 10_000:
        raise invalid(("discount_threshold_bp", "invalid"))
    settings, _ = CommercialSettings.objects.get_or_create()
    settings.discount_threshold_bp = bp
    settings.save()
    audit.record("commercial.settings.updated", "commercial_settings", settings.id, {"discount_threshold_bp": bp},
                 actor_id=actor.identity_id)  # fmt: skip
    return bp


def _unused() -> tuple[type[IntegrityError], type[datetime]]:
    return IntegrityError, datetime
