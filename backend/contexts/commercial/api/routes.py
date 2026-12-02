"""Commercial API (S1.4): catalogue, rate cards, cost rates, proposals, agreements and change orders. Thin: the
application layer holds every rule. Mutations of documents use ETag / If-Match (428 without, 412 when stale)."""

import re
import uuid
from dataclasses import asdict
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse
from ninja import Router, Schema
from ninja.params import HeaderEx, P, QueryEx
from ninja.responses import Status

from contexts.iam import policy

from ..application import agreements, catalogue, documents, proposals
from .schemas import (
    AgreementIn,
    AgreementOut,
    AgreementPatch,
    AgreementReviewIn,
    AgreementRowOut,
    ChangeLinesIn,
    ChangeOrderIn,
    ChangeOrderOut,
    ChangeReviewIn,
    ChangeSendIn,
    CommercialSettingsIn,
    CommercialSettingsOut,
    CostRateIn,
    CostRateOut,
    JobRoleIn,
    JobRoleOut,
    LinesIn,
    PreviewOut,
    ProposalIn,
    ProposalOut,
    ProposalPatch,
    RateCardIn,
    RateCardOut,
    ReviewIn,
    SendIn,
    ServiceIn,
    ServiceOut,
)

router = Router(tags=["commercial"])

CATALOGUE_READ = "catalogue:read"
CATALOGUE_MANAGE = "catalogue:manage"
ORG_SETTINGS = "org.settings:manage"
PDF_RESPONSE: dict[str, Any] = {
    "responses": {200: {"description": "PDF document", "content": {"application/pdf": {"schema": {"type": "string"}}}}}
}
IfMatch = HeaderEx[str | None, P(alias="If-Match")]


def _lock(if_match: str | None) -> int | None:
    """`If-Match: "3"` (or W/"3") -> 3; anything else is a version that cannot match."""
    if if_match is None:
        return None
    match = re.fullmatch(r'\s*(?:W/)?"?(\d{1,9})"?\s*', if_match)
    return int(match.group(1)) if match else -1


def _out[T: Schema](model: type[T], value: Any, response: HttpResponse | None = None) -> T:
    if response is not None:
        response["ETag"] = f'"{value.lock}"'
    return model.model_validate(asdict(value))


def _pdf(body: bytes, name: str) -> HttpResponse:
    response = HttpResponse(body, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{re.sub(r"[^A-Za-z0-9._-]", "_", name)}.pdf"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _lines(payload: Any) -> list[dict[str, Any]]:
    """Only the keys the client sent: an absent price means the rate-card price, absent allowance the default."""
    return [li.model_dump(exclude_none=True) for li in payload.lines]


# catalogue (FR-COM-01, FR-COM-02) --------------------------------------------------------------------------------


@router.get("/commercial/job-roles", response=list[JobRoleOut])
@policy.permission(CATALOGUE_READ)
def list_job_roles(request: HttpRequest) -> list[JobRoleOut]:
    return [_out(JobRoleOut, r) for r in catalogue.list_job_roles()]


@router.post("/commercial/job-roles", response={201: JobRoleOut})
@policy.permission(CATALOGUE_MANAGE)
def create_job_role(request: HttpRequest, payload: JobRoleIn) -> Status[JobRoleOut]:
    return Status(201, _out(JobRoleOut, catalogue.save_job_role(policy.current_actor(request), None, payload.dict())))


@router.patch("/commercial/job-roles/{role_id}", response=JobRoleOut)
@policy.permission(CATALOGUE_MANAGE)
def update_job_role(request: HttpRequest, role_id: uuid.UUID, payload: JobRoleIn) -> JobRoleOut:
    return _out(JobRoleOut, catalogue.save_job_role(policy.current_actor(request), role_id, payload.dict()))


@router.get("/commercial/services", response=list[ServiceOut])
@policy.permission(CATALOGUE_READ)
def list_services(request: HttpRequest, q: str = "") -> list[ServiceOut]:
    return [_out(ServiceOut, s) for s in catalogue.list_services(q)]


@router.post("/commercial/services", response={201: ServiceOut})
@policy.permission(CATALOGUE_MANAGE)
def create_service(request: HttpRequest, payload: ServiceIn) -> Status[ServiceOut]:
    return Status(201, _out(ServiceOut, catalogue.save_service(policy.current_actor(request), None, payload.dict())))


@router.put("/commercial/services/{service_id}", response=ServiceOut)
@policy.permission(CATALOGUE_MANAGE)
def update_service(request: HttpRequest, service_id: uuid.UUID, payload: ServiceIn) -> ServiceOut:
    return _out(ServiceOut, catalogue.save_service(policy.current_actor(request), service_id, payload.dict()))


@router.get("/commercial/rate-cards", response=list[RateCardOut])
@policy.permission(CATALOGUE_READ)
def list_rate_cards(request: HttpRequest) -> list[RateCardOut]:
    return [_out(RateCardOut, c) for c in catalogue.list_rate_cards()]


def _card(payload: RateCardIn) -> dict[str, Any]:
    data = payload.dict()
    data["valid_from"] = payload.valid_from.isoformat()
    data["valid_to"] = payload.valid_to.isoformat() if payload.valid_to else None
    return data


@router.post("/commercial/rate-cards", response={201: RateCardOut})
@policy.permission(CATALOGUE_MANAGE)
def create_rate_card(request: HttpRequest, payload: RateCardIn) -> Status[RateCardOut]:
    return Status(201, _out(RateCardOut, catalogue.save_rate_card(policy.current_actor(request), None, _card(payload))))


@router.put("/commercial/rate-cards/{card_id}", response=RateCardOut)
@policy.permission(CATALOGUE_MANAGE)
def update_rate_card(request: HttpRequest, card_id: uuid.UUID, payload: RateCardIn) -> RateCardOut:
    return _out(RateCardOut, catalogue.save_rate_card(policy.current_actor(request), card_id, _card(payload)))


@router.get("/commercial/cost-rates", response=list[CostRateOut])
@policy.permission(catalogue.COST_READ)
def list_cost_rates(request: HttpRequest) -> list[CostRateOut]:
    return [_out(CostRateOut, c) for c in catalogue.list_cost_rates(policy.current_actor(request))]


@router.post("/commercial/cost-rates", response={201: CostRateOut})
@policy.permission(catalogue.COST_MANAGE)
def save_cost_rate(request: HttpRequest, payload: CostRateIn) -> Status[CostRateOut]:
    data = {**payload.dict(), "valid_from": payload.valid_from.isoformat()}
    return Status(201, _out(CostRateOut, catalogue.save_cost_rate(policy.current_actor(request), data)))


@router.get("/commercial/settings", response=CommercialSettingsOut)
@policy.permission(proposals.READ)
def get_settings(request: HttpRequest) -> CommercialSettingsOut:
    return CommercialSettingsOut(discount_threshold_bp=proposals.threshold_bp())


@router.put("/commercial/settings", response=CommercialSettingsOut)
@policy.permission(ORG_SETTINGS)
def update_settings(request: HttpRequest, payload: CommercialSettingsIn) -> CommercialSettingsOut:
    bp = proposals.set_threshold(policy.current_actor(request), payload.discount_threshold_bp)
    return CommercialSettingsOut(discount_threshold_bp=bp)


# proposals (FR-COM-03; L-6, L-7) ---------------------------------------------------------------------------------


@router.get("/proposals", response=list[ProposalOut])
@policy.permission(proposals.READ)
def list_proposals(
    request: HttpRequest, status: QueryEx[str, P(alias="filter[status]")] = "",
    opportunity_id: QueryEx[uuid.UUID | None, P(alias="filter[opportunity_id]")] = None,
) -> list[ProposalOut]:  # fmt: skip
    rows = proposals.list_proposals(policy.current_actor(request), status=status, opportunity_id=opportunity_id)
    return [_out(ProposalOut, p) for p in rows]


@router.post("/proposals", response={201: ProposalOut})
@policy.permission(proposals.CREATE)
def create_proposal(request: HttpRequest, response: HttpResponse, payload: ProposalIn) -> Status[ProposalOut]:
    view = proposals.create_proposal(
        policy.current_actor(request), payload.opportunity_id, title=payload.title,
        legal_entity_id=payload.legal_entity_id, language=payload.language, valid_days=payload.valid_days,
    )  # fmt: skip
    response["Location"] = f"/api/v1/proposals/{view.id}"
    return Status(201, _out(ProposalOut, view, response))


@router.get("/proposals/{proposal_id}", response=ProposalOut)
@policy.permission(proposals.READ)
def get_proposal(request: HttpRequest, response: HttpResponse, proposal_id: uuid.UUID) -> ProposalOut:
    return _out(ProposalOut, proposals.get_proposal(policy.current_actor(request), proposal_id), response)


@router.patch("/proposals/{proposal_id}", response=ProposalOut)
@policy.permission(proposals.CREATE)
def update_proposal(
    request: HttpRequest, response: HttpResponse, proposal_id: uuid.UUID, payload: ProposalPatch,
    if_match: IfMatch = None,
) -> ProposalOut:  # fmt: skip
    data = payload.dict(exclude_unset=True)
    if data.get("valid_until"):
        data["valid_until"] = data["valid_until"].isoformat()
    view = proposals.update_proposal(policy.current_actor(request), proposal_id, data, lock=_lock(if_match))
    return _out(ProposalOut, view, response)


@router.post("/proposals/{proposal_id}/preview", response=PreviewOut)
@policy.permission(proposals.CREATE)
def preview_proposal(request: HttpRequest, proposal_id: uuid.UUID, payload: LinesIn) -> PreviewOut:
    """Server-computed totals for lines being edited (nothing is saved)."""
    return _out(PreviewOut, proposals.preview(policy.current_actor(request), proposal_id, _lines(payload)))


@router.put("/proposals/{proposal_id}/lines", response=ProposalOut)
@policy.permission(proposals.CREATE)
def set_proposal_lines(
    request: HttpRequest, response: HttpResponse, proposal_id: uuid.UUID, payload: LinesIn, if_match: IfMatch = None
) -> ProposalOut:
    view = proposals.set_lines(policy.current_actor(request), proposal_id, _lines(payload), lock=_lock(if_match))
    return _out(ProposalOut, view, response)


@router.post("/proposals/{proposal_id}/submit", response=ProposalOut)
@policy.permission(proposals.CREATE)
def submit_proposal(
    request: HttpRequest, response: HttpResponse, proposal_id: uuid.UUID, if_match: IfMatch = None
) -> ProposalOut:
    view = proposals.submit(policy.current_actor(request), proposal_id, lock=_lock(if_match))
    return _out(ProposalOut, view, response)


@router.post("/proposals/{proposal_id}/review", response=ProposalOut)
@policy.permission(proposals.APPROVE)
def review_proposal(
    request: HttpRequest, response: HttpResponse, proposal_id: uuid.UUID, payload: ReviewIn, if_match: IfMatch = None
) -> ProposalOut:
    view = proposals.review(
        policy.current_actor(request), proposal_id, decision=payload.decision, comment=payload.comment,
        lock=_lock(if_match),
    )  # fmt: skip
    return _out(ProposalOut, view, response)


@router.post("/proposals/{proposal_id}/new-version", response={201: ProposalOut})
@policy.permission(proposals.CREATE)
def new_proposal_version(request: HttpRequest, response: HttpResponse, proposal_id: uuid.UUID) -> Status[ProposalOut]:
    view = proposals.new_version(policy.current_actor(request), proposal_id)
    response["Location"] = f"/api/v1/proposals/{view.id}"
    return Status(201, _out(ProposalOut, view, response))


@router.post("/proposals/{proposal_id}/send", response=ProposalOut)
@policy.permission(proposals.CREATE)
def send_proposal(
    request: HttpRequest, response: HttpResponse, proposal_id: uuid.UUID, payload: SendIn, if_match: IfMatch = None
) -> ProposalOut:
    """E-mails a single-use decision link to the client. The link is never returned to the sender."""
    view, _ = proposals.send(policy.current_actor(request), proposal_id, email=payload.email, lock=_lock(if_match))
    return _out(ProposalOut, view, response)


@router.get("/proposals/{proposal_id}/pdf", openapi_extra=PDF_RESPONSE)
@policy.permission(proposals.READ)
def proposal_pdf(request: HttpRequest, proposal_id: uuid.UUID) -> HttpResponse:
    name, body = documents.proposal_file(policy.current_actor(request), proposal_id)
    return _pdf(body, name)


# agreements (FR-COM-05; L-8, L-9, L-10) --------------------------------------------------------------------------


@router.get("/agreements", response=list[AgreementRowOut])
@policy.permission(agreements.READ)
def list_agreements(
    request: HttpRequest, company_id: QueryEx[uuid.UUID | None, P(alias="filter[company_id]")] = None,
    status: QueryEx[str, P(alias="filter[status]")] = "",
) -> list[AgreementRowOut]:  # fmt: skip
    rows = agreements.list_agreements(policy.current_actor(request), company_id=company_id, status=status)
    return [_out(AgreementRowOut, a) for a in rows]


@router.post("/agreements", response={201: AgreementOut})
@policy.permission(agreements.DRAFT)
def create_agreement(request: HttpRequest, response: HttpResponse, payload: AgreementIn) -> Status[AgreementOut]:
    actor = policy.current_actor(request)
    if (payload.proposal_id is None) == (payload.opportunity_id is None):
        raise proposals.invalid(("proposal_id", "one_source_required"))
    if payload.proposal_id is not None:
        view = agreements.from_proposal(actor, payload.proposal_id, kind=payload.kind, confirm_won=payload.confirm_won)
    else:
        assert payload.opportunity_id is not None
        view = agreements.from_opportunity(
            actor, payload.opportunity_id, kind=payload.kind, confirm_won=payload.confirm_won,
            legal_entity_id=payload.legal_entity_id,
        )  # fmt: skip
    response["Location"] = f"/api/v1/agreements/{view.id}"
    return Status(201, _out(AgreementOut, view, response))


@router.get("/agreements/{agreement_id}", response=AgreementOut)
@policy.permission(agreements.READ)
def get_agreement(request: HttpRequest, response: HttpResponse, agreement_id: uuid.UUID) -> AgreementOut:
    return _out(AgreementOut, agreements.get_agreement(policy.current_actor(request), agreement_id), response)


@router.patch("/agreements/{agreement_id}", response=AgreementOut)
@policy.permission(agreements.DRAFT)
def update_agreement(
    request: HttpRequest, response: HttpResponse, agreement_id: uuid.UUID, payload: AgreementPatch,
    if_match: IfMatch = None,
) -> AgreementOut:  # fmt: skip
    data = payload.dict(exclude_unset=True)
    for name in ("start_date", "end_date"):
        if data.get(name):
            data[name] = data[name].isoformat()
    if payload.lines is not None:
        data["lines"] = [li.model_dump(exclude_none=True) for li in payload.lines]
    if payload.billing is not None:
        data["billing"] = [{**b.dict(), "due_date": b.due_date.isoformat()} for b in payload.billing]
    view = agreements.update_draft(policy.current_actor(request), agreement_id, data, lock=_lock(if_match))
    return _out(AgreementOut, view, response)


@router.post("/agreements/{agreement_id}/submit", response=AgreementOut)
@policy.permission(agreements.DRAFT)
def submit_agreement(
    request: HttpRequest, response: HttpResponse, agreement_id: uuid.UUID, if_match: IfMatch = None
) -> AgreementOut:
    view = agreements.submit(policy.current_actor(request), agreement_id, lock=_lock(if_match))
    return _out(AgreementOut, view, response)


@router.post("/agreements/{agreement_id}/review", response=AgreementOut)
@policy.permission(agreements.APPROVE)
def review_agreement(
    request: HttpRequest, response: HttpResponse, agreement_id: uuid.UUID, payload: AgreementReviewIn,
    if_match: IfMatch = None,
) -> AgreementOut:  # fmt: skip
    view = agreements.review(
        policy.current_actor(request), agreement_id, decision=payload.decision, comment=payload.comment,
        lock=_lock(if_match),
    )  # fmt: skip
    return _out(AgreementOut, view, response)


@router.post("/agreements/{agreement_id}/activate", response=AgreementOut)
@policy.permission(agreements.DRAFT)
def activate_agreement(
    request: HttpRequest, response: HttpResponse, agreement_id: uuid.UUID, if_match: IfMatch = None
) -> AgreementOut:
    view = agreements.activate(policy.current_actor(request), agreement_id, lock=_lock(if_match))
    return _out(AgreementOut, view, response)


# change orders (FR-COM-06; SOD-5) --------------------------------------------------------------------------------


@router.get("/agreements/{agreement_id}/change-orders", response=list[ChangeOrderOut])
@policy.permission(agreements.CO_READ)
def list_change_orders(request: HttpRequest, agreement_id: uuid.UUID) -> list[ChangeOrderOut]:
    return [_out(ChangeOrderOut, c) for c in agreements.list_change_orders(policy.current_actor(request), agreement_id)]


@router.post("/agreements/{agreement_id}/change-orders", response={201: ChangeOrderOut})
@policy.permission(agreements.CO_MANAGE)
def create_change_order(
    request: HttpRequest, response: HttpResponse, agreement_id: uuid.UUID, payload: ChangeOrderIn
) -> Status[ChangeOrderOut]:
    view = agreements.create_change_order(
        policy.current_actor(request), agreement_id, title=payload.title, reason=payload.reason
    )
    response["Location"] = f"/api/v1/change-orders/{view.id}"
    return Status(201, _out(ChangeOrderOut, view, response))


@router.get("/change-orders/{change_order_id}", response=ChangeOrderOut)
@policy.permission(agreements.CO_READ)
def get_change_order(request: HttpRequest, response: HttpResponse, change_order_id: uuid.UUID) -> ChangeOrderOut:
    return _out(ChangeOrderOut, agreements.get_change_order(policy.current_actor(request), change_order_id), response)


@router.put("/change-orders/{change_order_id}/lines", response=ChangeOrderOut)
@policy.permission(agreements.CO_MANAGE)
def set_change_lines(
    request: HttpRequest, response: HttpResponse, change_order_id: uuid.UUID, payload: ChangeLinesIn,
    if_match: IfMatch = None,
) -> ChangeOrderOut:  # fmt: skip
    view = agreements.set_change_lines(
        policy.current_actor(request), change_order_id, _lines(payload), billing_date=payload.billing_date,
        lock=_lock(if_match),
    )  # fmt: skip
    return _out(ChangeOrderOut, view, response)


@router.post("/change-orders/{change_order_id}/submit", response=ChangeOrderOut)
@policy.permission(agreements.CO_MANAGE)
def submit_change_order(
    request: HttpRequest, response: HttpResponse, change_order_id: uuid.UUID, if_match: IfMatch = None
) -> ChangeOrderOut:
    view = agreements.submit_change_order(policy.current_actor(request), change_order_id, lock=_lock(if_match))
    return _out(ChangeOrderOut, view, response)


@router.post("/change-orders/{change_order_id}/review", response=ChangeOrderOut)
@policy.permission(agreements.APPROVE)
def review_change_order(
    request: HttpRequest, response: HttpResponse, change_order_id: uuid.UUID, payload: ChangeReviewIn,
    if_match: IfMatch = None,
) -> ChangeOrderOut:  # fmt: skip
    view = agreements.review_change_order(
        policy.current_actor(request), change_order_id, decision=payload.decision, comment=payload.comment,
        lock=_lock(if_match),
    )  # fmt: skip
    return _out(ChangeOrderOut, view, response)


@router.post("/change-orders/{change_order_id}/send", response=ChangeOrderOut)
@policy.permission(agreements.CO_MANAGE)
def send_change_order(
    request: HttpRequest, response: HttpResponse, change_order_id: uuid.UUID, payload: ChangeSendIn,
    if_match: IfMatch = None,
) -> ChangeOrderOut:  # fmt: skip
    view, _ = agreements.send_change_order(
        policy.current_actor(request), change_order_id, email=payload.email, language=payload.language,
        lock=_lock(if_match),
    )  # fmt: skip
    return _out(ChangeOrderOut, view, response)


@router.post("/change-orders/{change_order_id}/apply", response=AgreementOut)
@policy.permission(agreements.CO_MANAGE)
def apply_change_order(
    request: HttpRequest, response: HttpResponse, change_order_id: uuid.UUID, if_match: IfMatch = None
) -> AgreementOut:
    view = agreements.apply_change_order(policy.current_actor(request), change_order_id, lock=_lock(if_match))
    return _out(AgreementOut, view, response)


@router.get("/change-orders/{change_order_id}/pdf", openapi_extra=PDF_RESPONSE)
@policy.permission(agreements.CO_READ)
def change_order_pdf(
    request: HttpRequest, change_order_id: uuid.UUID, lang: Literal["en", "ar"] = "en"
) -> HttpResponse:
    name, body = documents.change_order_file(policy.current_actor(request), change_order_id, lang)
    return _pdf(body, name)
