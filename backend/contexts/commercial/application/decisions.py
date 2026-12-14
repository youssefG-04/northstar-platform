"""The client side of a decision link (no user session). Every call runs inside the token's tenant; an unknown,
used or expired token is always 'not found', so the answer never reveals which of those it was."""

import uuid
from dataclasses import dataclass
from datetime import date

from kernel import audit, clock
from kernel.problems import Problem

from ..domain.pricing import half_up
from ..infrastructure.models import AcceptanceToken, ChangeOrder, Proposal
from . import acceptance, documents
from .agreements import record_change_decision
from .proposals import invalid, record_decision


@dataclass(frozen=True)
class DecisionLine:
    description: str
    quantity: str
    total_minor: int


@dataclass(frozen=True)
class DecisionView:
    kind: str  # "proposal" | "change_order"
    number: str
    title: str
    organization_name: str
    client_name: str
    language: str
    currency: str
    total_minor: int
    valid_until: date | None
    lines: list[DecisionLine]


def _target(row: AcceptanceToken) -> Proposal | ChangeOrder:
    model = Proposal if row.target_type == "proposal" else ChangeOrder
    related = (
        ("company", "legal_entity") if model is Proposal
        else ("agreement__company", "agreement__legal_entity", "agreement__proposal")
    )  # fmt: skip
    target = model.objects.select_related(*related).filter(id=row.target_id).first()
    if target is None:
        raise Problem("not_found")
    return target


def _pick(lang: str, en: str, ar: str) -> str:
    return (ar or en) if lang == "ar" else (en or ar)


def language_of(target: Proposal | ChangeOrder) -> str:
    """A proposal's own language; a change order follows the proposal its agreement came from (else English)."""
    if isinstance(target, Proposal):
        return target.language
    proposal = target.agreement.proposal
    return proposal.language if proposal is not None else "en"


def describe(target: Proposal | ChangeOrder, lang: str | None = None) -> DecisionView:
    """What a decision is about, in `lang` (the portal reader's), else in the document's own language."""
    lang = lang or language_of(target)
    if isinstance(target, Proposal):
        entity, company = target.legal_entity, target.company
        lines = [
            DecisionLine(
                _pick(lang, li.description_en, li.description_ar), str(li.quantity.normalize()), li.total_minor
            )
            for li in target.lines.order_by("position", "id")
        ]
        return DecisionView(
            "proposal", target.number, target.title, _pick(lang, entity.name_en, entity.name_ar),
            _pick(lang, company.name_en, company.name_ar), lang, target.currency, target.total_minor,
            target.valid_until, lines,
        )  # fmt: skip
    agreement = target.agreement
    entity, company = agreement.legal_entity, agreement.company
    lines = [
        DecisionLine(_pick(lang, li.description_en, li.description_ar), str(li.quantity_delta.normalize()),
                     half_up(li.quantity_delta * li.unit_price_minor))
        for li in target.lines.all()
    ]  # fmt: skip
    return DecisionView(
        "change_order", target.number, target.title, _pick(lang, entity.name_en, entity.name_ar),
        _pick(lang, company.name_en, company.name_ar), lang, agreement.currency, target.delta_total_minor, None, lines,
    )  # fmt: skip


def view(token: str) -> DecisionView:
    with acceptance.in_tenant(token):
        return describe(_target(acceptance.open_token(token)))


def pdf(token: str, lang: str | None) -> tuple[str, bytes]:
    with acceptance.in_tenant(token):
        row = acceptance.open_token(token)
        return document(_target(row), lang)


def document(target: Proposal | ChangeOrder, lang: str | None) -> tuple[str, bytes]:
    if isinstance(target, Proposal):
        return target.number, documents.proposal_pdf(target)
    return target.number, documents.change_order_pdf(target, lang if lang in ("en", "ar") else language_of(target))


def locked(model: type[Proposal] | type[ChangeOrder], target_id: uuid.UUID) -> Proposal | ChangeOrder:
    if model is Proposal:
        return (
            Proposal.objects.select_for_update(of=("self",)).select_related("company", "legal_entity").get(id=target_id)
        )
    return (
        ChangeOrder.objects.select_for_update(of=("self",))
        .select_related("agreement__company", "agreement__legal_entity", "agreement__proposal")
        .get(id=target_id)
    )


def record(target: Proposal | ChangeOrder, *, accept: bool, name: str, comment: str) -> Proposal | ChangeOrder:
    if isinstance(target, Proposal):
        record_decision(target, accepted=accept, name=name, comment=comment)
    else:
        record_change_decision(target, accepted=accept, name=name)
    return target


def decide(token: str, *, accept: bool, name: str, comment: str, ip: str, user_agent: str) -> DecisionView:
    """Record the client's decision once. The signer's typed name, time, address and browser are kept as evidence."""
    if not name.strip():
        raise invalid(("name", "required"))
    if not accept and not comment.strip():
        raise invalid(("comment", "required"))
    with acceptance.in_tenant(token):
        row = acceptance.open_token(token)
        target = record(locked(type(_target(row)), row.target_id), accept=accept, name=name, comment=comment)
        row.used_at, row.decision = clock.now(), "accepted" if accept else "declined"
        row.signer_name, row.comment = name.strip()[:200], comment.strip()[:5000]
        row.ip, row.user_agent = ip[:64], user_agent[:300]
        row.save()
        audit.record("commercial.decision_link.used", row.target_type, row.target_id,
                     {"decision": row.decision, "signer": row.signer_name, "ip": row.ip})  # fmt: skip
        return describe(target)
