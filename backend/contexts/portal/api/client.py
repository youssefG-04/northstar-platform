"""The portal API (API_SPECIFICATION §8): the only routes client users have. Every response is an allowlist of its own
(SOD-8): no cost, pay, personal or internal field exists in these schemas, and the contract test pins their fields."""

import re
import uuid
from dataclasses import asdict
from datetime import date, datetime
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from ninja import Field, Router, Schema
from ninja.responses import Status

from contexts.billing.application import client as billing
from contexts.commercial.application import client as commercial
from contexts.crm.application import companies as crm
from contexts.delivery.application import client_reviews as delivery
from contexts.iam import policy

from ..application import access, brand, desk

router = Router(tags=["client portal"])
Kind = Literal["deliverable", "proposal", "change_order"]
DocumentKind = Literal["proposal", "change_order"]
Language = Literal["en", "ar"]
PDF_RESPONSE: dict[str, Any] = {
    "responses": {200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}}
}
FILE_RESPONSE: dict[str, Any] = {"responses": {302: {"description": "A link to the file, valid for minutes"}}}


class PortalItem(Schema):
    kind: Kind
    id: uuid.UUID
    version: int
    title: str
    number: str
    status: Literal["open", "approved", "changes_requested", "declined"]
    due_on: date | None
    currency: str
    total_minor: int | None
    at: datetime


class PortalOwed(Schema):
    currency: str
    owed_minor: int
    overdue_minor: int


class PortalHome(Schema):
    agency_name: str
    client_name_en: str
    client_name_ar: str
    has_logo: bool
    accent_light: str
    accent_dark: str
    waiting: list[PortalItem]
    owed: list[PortalOwed]


class PortalComment(Schema):
    id: uuid.UUID
    author_name: str
    from_client: bool
    body: str
    created_at: datetime


class PortalLine(Schema):
    description: str
    quantity: str
    total_minor: int


class PortalApproval(Schema):
    item: PortalItem
    message: str
    from_name: str  # who asked, or the legal entity offering
    decided_by_name: str
    project_name: str
    link: str
    file_name: str
    file_type: str
    comments: list[PortalComment]
    lines: list[PortalLine]


class PortalDecision(Schema):
    version: int
    approve: bool
    comment: str = Field("", max_length=5000)


class PortalCommentIn(Schema):
    comment: str = Field(max_length=5000)


class PortalInvoice(Schema):
    id: uuid.UUID
    number: str
    seller_name_en: str
    seller_name_ar: str
    issue_date: date
    due_date: date
    currency: str
    total_minor: int
    paid_minor: int
    credited_minor: int
    owed_minor: int
    status: Literal["paid", "due", "overdue"]


class PortalStatementLine(Schema):
    kind: Literal["invoice", "payment", "credit_note"]
    on: date
    reference: str
    amount_minor: int
    balance_minor: int


class PortalStatement(Schema):
    currency: str
    owed_minor: int
    overdue_minor: int
    lines: list[PortalStatementLine]


def _client(request: HttpRequest) -> tuple[policy.Actor, uuid.UUID]:
    actor = policy.current_actor(request)
    return actor, access.company_of(actor)


def _item(item: desk.Item) -> PortalItem:
    return PortalItem.model_validate(asdict(item))


def _deliverable(d: delivery.ClientItemDetail) -> PortalApproval:
    return PortalApproval(
        item=_item(desk.of_deliverable(d.item)), message=d.message, from_name=d.requested_by_name,
        decided_by_name=d.decided_by_name, project_name=d.project_name, link=d.link, file_name=d.file_name,
        file_type=d.file_type, lines=[],
        comments=[PortalComment(id=c.id, author_name=c.author_name, from_client=c.from_client, body=c.body,
                                created_at=c.created_at) for c in d.comments],
    )  # fmt: skip


def _document(d: commercial.DocumentDetail) -> PortalApproval:
    return PortalApproval(
        item=_item(desk.of_document(d.document)), message="", from_name=d.view.organization_name,
        decided_by_name=d.decided_by_name, project_name="", link="", file_name="", file_type="", comments=[],
        lines=[PortalLine(description=li.description, quantity=li.quantity, total_minor=li.total_minor)
               for li in d.view.lines],
    )  # fmt: skip


@router.get("/home", response=PortalHome)
@policy.client("portal.approvals")
def home(request: HttpRequest) -> PortalHome:
    actor, company_id = _client(request)
    look = brand.get()
    en, ar = crm.company_names([company_id])[company_id]
    return PortalHome(
        agency_name=brand.agency_name(actor), client_name_en=en, client_name_ar=ar, has_logo=look.logo_id is not None,
        accent_light=look.accent_light, accent_dark=look.accent_dark,
        waiting=[_item(i) for i in desk.items(actor, company_id, waiting=True)],
        owed=[PortalOwed(currency=s.currency, owed_minor=s.owed_minor, overdue_minor=s.overdue_minor)
              for s in desk.owed(actor, company_id)],
    )  # fmt: skip


@router.get("/logo", openapi_extra=FILE_RESPONSE)
@policy.client("portal.approvals")
def logo(request: HttpRequest) -> HttpResponseRedirect:
    return HttpResponseRedirect(brand.logo_url(policy.current_actor(request)))


@router.get("/approvals", response=list[PortalItem])
@policy.client("portal.approvals")
def list_approvals(request: HttpRequest, waiting: bool = True) -> list[PortalItem]:
    """What waits for the client's decision, or what they decided before."""
    actor, company_id = _client(request)
    return [_item(i) for i in desk.items(actor, company_id, waiting=waiting)]


@router.get("/approvals/{kind}/{item_id}", response=PortalApproval)
@policy.client("portal.approvals")
def get_approval(request: HttpRequest, kind: Kind, item_id: uuid.UUID) -> PortalApproval:
    actor, company_id = _client(request)
    desk.check(actor, kind)
    if kind == "deliverable":
        return _deliverable(delivery.client_detail(company_id, item_id))
    return _document(commercial.document(company_id, kind, item_id))


@router.post("/approvals/{kind}/{item_id}/decide", response=PortalApproval)
@policy.client("portal.approvals")
def decide(request: HttpRequest, kind: Kind, item_id: uuid.UUID, payload: PortalDecision) -> PortalApproval:
    """N-4: the decision names the version the client looked at. Anything but approval needs a comment."""
    actor, company_id = _client(request)
    desk.check(actor, kind)
    if kind == "deliverable":
        return _deliverable(delivery.client_decide(actor, company_id, item_id, number=payload.version,
                                                   approve=payload.approve, text=payload.comment))  # fmt: skip
    return _document(commercial.decide(
        actor, company_id, kind, item_id, version=payload.version, accept=payload.approve,
        name=access.signer(actor), comment=payload.comment, ip=request.META.get("REMOTE_ADDR", ""),
        user_agent=request.headers.get("User-Agent", ""),
    ))  # fmt: skip


@router.post("/approvals/deliverable/{item_id}/comments", response={201: PortalApproval})
@policy.client("portal.approvals")
def add_comment(request: HttpRequest, item_id: uuid.UUID, payload: PortalCommentIn) -> Status[PortalApproval]:
    actor, company_id = _client(request)
    return Status(201, _deliverable(delivery.client_comment(actor, company_id, item_id, payload.comment)))


@router.get("/approvals/deliverable/{item_id}/file", openapi_extra=FILE_RESPONSE)
@policy.client("portal.approvals")
def approval_file(request: HttpRequest, item_id: uuid.UUID) -> HttpResponseRedirect:
    actor, company_id = _client(request)
    return HttpResponseRedirect(delivery.client_file(actor, company_id, item_id))


def _pdf(name: str, body: bytes) -> HttpResponse:
    response = HttpResponse(body, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{re.sub(r"[^A-Za-z0-9._-]", "_", name)}.pdf"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/documents/{kind}/{item_id}/pdf", openapi_extra=PDF_RESPONSE)
@policy.client("portal.approvals")
def document_pdf(request: HttpRequest, kind: DocumentKind, item_id: uuid.UUID, lang: Language = "en") -> HttpResponse:
    actor, company_id = _client(request)
    desk.check(actor, kind)
    return _pdf(*commercial.pdf(company_id, kind, item_id, lang))


@router.get("/invoices", response=list[PortalInvoice])
@policy.client("finance.invoices")
def list_invoices(request: HttpRequest) -> list[PortalInvoice]:
    _, company_id = _client(request)
    return [PortalInvoice.model_validate(asdict(i)) for i in billing.invoices(company_id)]


@router.get("/statements", response=list[PortalStatement])
@policy.client("finance.invoices")
def list_statements(request: HttpRequest) -> list[PortalStatement]:
    _, company_id = _client(request)
    return [PortalStatement.model_validate(asdict(s)) for s in billing.statements(company_id)]


@router.get("/invoices/{invoice_id}/pdf", openapi_extra=PDF_RESPONSE)
@policy.client("finance.invoices")
def invoice_pdf(request: HttpRequest, invoice_id: uuid.UUID, lang: Language = "en") -> HttpResponse:
    _, company_id = _client(request)
    return _pdf(*billing.invoice_pdf(company_id, invoice_id, lang))
