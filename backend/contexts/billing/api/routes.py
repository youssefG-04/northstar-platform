"""Billing API (S1.7a): invoice runs, invoices, their PDF and the client's link. Thin: the application layer holds the
rules (L-13, SOD-5, N-5 to N-7)."""

import re
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse
from ninja import Field, Router, Schema
from ninja.params import HeaderEx, P, QueryEx
from ninja.responses import Status

from contexts.iam import policy
from kernel.idempotency import IdempotencyConflict, run_idempotent
from kernel.problems import Problem

from ..application import documents, invoices, runs
from ..policies import DRAFT, ISSUE, READ

router = Router(tags=["billing"])
public_router = Router(tags=["billing"], auth=None)
SETTINGS = "finance.settings:manage"
IfMatch = HeaderEx[str | None, P(alias="If-Match")]
IdempotencyKey = HeaderEx[str | None, P(alias="Idempotency-Key")]
Language = Literal["en", "ar"]
PDF_RESPONSE = {
    "responses": {200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}}
}


def _lock(if_match: str | None) -> int | None:
    if if_match is None:
        return None
    match = re.fullmatch(r'\s*(?:W/)?"?(\d{1,9})"?\s*', if_match)
    return int(match.group(1)) if match else -1


# schemas ----------------------------------------------------------------------------------------------------------


class InvoiceLineOut(Schema):
    id: uuid.UUID
    kind: Literal["schedule", "retainer", "overage", "time", "manual"]
    project_id: uuid.UUID | None
    project_name: str
    period_start: date | None
    period_end: date | None
    reason: str
    description_en: str
    description_ar: str
    unit: str
    quantity: str
    unit_price_minor: int
    tax_included: bool
    tax_code_id: uuid.UUID | None
    tax_bp: int
    net_minor: int
    tax_minor: int
    total_minor: int


class InvoiceRowOut(Schema):
    id: uuid.UUID
    number: str
    status: Literal["draft", "issued", "void"]
    run_id: uuid.UUID | None
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    agreement_id: uuid.UUID
    agreement_number: str
    agreement_name: str
    currency: str
    total_minor: int
    issue_date: date | None
    due_date: date | None
    issues: list[Literal["no_lines", "missing_tax_code", "no_fx_rate"]]
    needs_second_person: bool
    version: int


class InvoiceOut(InvoiceRowOut):
    legal_entity_id: uuid.UUID
    entity_name_en: str
    entity_name_ar: str
    payment_terms_days: int
    net_minor: int
    tax_minor: int
    base_currency: str
    base_total_minor: int | None
    fx_rate: str | None
    fx_source: str
    fx_date: date | None
    edited_by_name: str
    approved_by_name: str
    issued_by_name: str
    sent_to: str
    lines: list[InvoiceLineOut]
    approval_id: uuid.UUID | None
    can_edit: bool
    can_issue: bool
    can_request_approval: bool


class InvoiceIn(Schema):
    agreement_id: uuid.UUID


class InvoiceLineIn(Schema):
    id: uuid.UUID | None = None  # an existing line; work already billed keeps its quantity and price
    description_en: str = Field("", max_length=500)
    description_ar: str = Field("", max_length=500)
    tax_code_id: uuid.UUID | None = None
    unit: Literal["hour", "day", "deliverable", "month", "item"] = "item"
    quantity: Decimal = Field(Decimal(1), max_digits=14, decimal_places=5)
    unit_price_minor: int = Field(0, ge=0, le=10**13)
    reason: str = Field("", max_length=300)


class InvoicePatch(Schema):
    payment_terms_days: int | None = Field(None, ge=0, le=365)
    lines: list[InvoiceLineIn] | None = Field(None, max_length=invoices.MAX_LINES)


class InvoiceIssueIn(Schema):
    today: date | None = None  # where the person is: the invoice's date


class InvoiceSendIn(Schema):
    email: str = Field(..., max_length=254)
    language: Language = "en"


class RunExceptionOut(Schema):
    code: Literal[
        "unapproved_time", "time_without_rate", "currency_mismatch", "overage_without_terms", "closed_agreement"
    ]
    agreement_id: uuid.UUID
    agreement_number: str
    agreement_name: str
    company_name_en: str
    company_name_ar: str
    minutes: int
    currency: str


class RunRowOut(Schema):
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    through: date
    created_at: datetime
    created_by_name: str
    drafts: int
    invoices: int


class RunOut(RunRowOut):
    exceptions: list[RunExceptionOut]
    proposals: list[InvoiceRowOut]


class RunIn(Schema):
    legal_entity_id: uuid.UUID | None = None
    through: date
    kinds: list[Literal["fixed", "tm", "retainer"]] = Field(default_factory=list, max_length=3)
    company_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


class BillingSettingsSchema(Schema):
    approval_threshold_minor: int | None = Field(None, ge=0, le=10**15)


def _invoice_body(view: invoices.InvoiceView) -> dict[str, Any]:
    body = asdict(view)
    body["fx_rate"] = f"{view.fx_rate:f}" if view.fx_rate is not None else None
    for line in body["lines"]:
        line["quantity"] = f"{line['quantity']:f}"
    return body


def _invoice(view: invoices.InvoiceView, response: HttpResponse) -> InvoiceOut:
    response["ETag"] = f'"{view.version}"'
    return InvoiceOut.model_validate(_invoice_body(view))


def _idempotent(key: str | None, endpoint: str, body: Any, work: Callable[[], tuple[int, Any]]) -> Any:
    if not key:
        raise Problem("idempotency.key_required")
    try:
        return run_idempotent(key[:200], endpoint, body, work).body
    except IdempotencyConflict:
        raise Problem("idempotency.key_reused") from None


# runs -------------------------------------------------------------------------------------------------------------


@router.get("/invoice-runs", response=list[RunRowOut])
@policy.permission(DRAFT)
def list_runs(request: HttpRequest) -> list[RunRowOut]:
    return [RunRowOut.model_validate(asdict(r)) for r in runs.list_runs(policy.current_actor(request))]


@router.post("/invoice-runs", response={201: RunOut})
@policy.permission(DRAFT)
def start_run(request: HttpRequest, payload: RunIn) -> Status[RunOut]:
    """Draft an invoice for every agreement with something due and not billed yet (FR-FIN-02)."""
    view = runs.start(policy.current_actor(request), legal_entity_id=payload.legal_entity_id, through=payload.through,
                      kinds=payload.kinds, company_ids=payload.company_ids)  # fmt: skip
    return Status(201, RunOut.model_validate(asdict(view)))


@router.get("/invoice-runs/{run_id}", response=RunOut)
@policy.permission(DRAFT)
def get_run(request: HttpRequest, run_id: uuid.UUID) -> RunOut:
    return RunOut.model_validate(asdict(runs.get_run(policy.current_actor(request), run_id)))


# invoices ---------------------------------------------------------------------------------------------------------


@router.get("/invoices", response=list[InvoiceRowOut])
@policy.permission(READ)
def list_invoices(
    request: HttpRequest,
    status: QueryEx[Literal["", "draft", "issued", "void"], P(alias="filter[status]")] = "",
    company: QueryEx[uuid.UUID | None, P(alias="filter[company]")] = None,
) -> list[InvoiceRowOut]:
    rows = invoices.list_invoices(policy.current_actor(request), status=status, company_id=company)
    return [InvoiceRowOut.model_validate(asdict(r)) for r in rows]


@router.post("/invoices", response={201: InvoiceOut})
@policy.permission(DRAFT)
def create_invoice(request: HttpRequest, response: HttpResponse, payload: InvoiceIn) -> Status[InvoiceOut]:
    """An empty draft for an approved agreement, to bill something by hand."""
    view = invoices.create(policy.current_actor(request), payload.agreement_id)
    return Status(201, _invoice(view, response))


@router.get("/invoices/settings", response=BillingSettingsSchema)
@policy.permission(SETTINGS, DRAFT)
def get_settings(request: HttpRequest) -> BillingSettingsSchema:
    return BillingSettingsSchema(approval_threshold_minor=invoices.threshold())


@router.put("/invoices/settings", response=BillingSettingsSchema)
@policy.permission(SETTINGS)
def put_settings(request: HttpRequest, payload: BillingSettingsSchema) -> BillingSettingsSchema:
    """SOD-5: from which amount an invoice needs a second person (in the company's currency; none: never)."""
    value = invoices.set_threshold(policy.current_actor(request), payload.approval_threshold_minor)
    return BillingSettingsSchema(approval_threshold_minor=value)


@router.get("/invoices/{invoice_id}", response=InvoiceOut)
@policy.permission(READ)
def get_invoice(request: HttpRequest, response: HttpResponse, invoice_id: uuid.UUID) -> InvoiceOut:
    return _invoice(invoices.get_invoice(policy.current_actor(request), invoice_id), response)


@router.patch("/invoices/{invoice_id}", response=InvoiceOut)
@policy.permission(DRAFT)
def update_invoice(
    request: HttpRequest, response: HttpResponse, invoice_id: uuid.UUID, payload: InvoicePatch, if_match: IfMatch = None
) -> InvoiceOut:
    """Set a draft's lines and terms. Issued invoices never change (L-13)."""
    data = payload.model_dump()
    return _invoice(invoices.update(policy.current_actor(request), invoice_id, data, lock=_lock(if_match)), response)


@router.post("/invoices/{invoice_id}/void-draft", response=InvoiceOut)
@policy.permission(DRAFT)
def void_draft(
    request: HttpRequest, response: HttpResponse, invoice_id: uuid.UUID, if_match: IfMatch = None
) -> InvoiceOut:
    """Discard a draft. What it billed can be billed again."""
    return _invoice(invoices.void_draft(policy.current_actor(request), invoice_id, lock=_lock(if_match)), response)


@router.post("/invoices/{invoice_id}/request-approval", response=InvoiceOut)
@policy.permission(DRAFT)
def request_approval(
    request: HttpRequest, response: HttpResponse, invoice_id: uuid.UUID, if_match: IfMatch = None
) -> InvoiceOut:
    """SOD-5: ask someone else to approve a large invoice one prepared oneself."""
    view = invoices.request_approval(policy.current_actor(request), invoice_id, lock=_lock(if_match))
    return _invoice(view, response)


@router.post("/invoices/{invoice_id}/issue", response=InvoiceOut)
@policy.permission(ISSUE)
def issue_invoice(
    request: HttpRequest, response: HttpResponse, invoice_id: uuid.UUID, payload: InvoiceIssueIn,
    if_match: IfMatch = None, idempotency_key: IdempotencyKey = None,
) -> InvoiceOut:  # fmt: skip
    """Number and freeze the invoice (L-13, N-5). Repeating the request with the same Idempotency-Key is safe."""
    actor = policy.current_actor(request)

    def work() -> tuple[int, Any]:
        view = invoices.issue(actor, invoice_id, day=payload.today, lock=_lock(if_match))
        return 200, InvoiceOut.model_validate(_invoice_body(view)).model_dump(mode="json")

    body = _idempotent(idempotency_key, f"POST /invoices/{invoice_id}/issue", payload.model_dump(mode="json"), work)
    response["ETag"] = f'"{body["version"]}"'
    return InvoiceOut.model_validate(body)


@router.post("/invoices/{invoice_id}/send", response=InvoiceOut)
@policy.permission(ISSUE)
def send_invoice(
    request: HttpRequest, response: HttpResponse, invoice_id: uuid.UUID, payload: InvoiceSendIn,
    if_match: IfMatch = None,
) -> InvoiceOut:  # fmt: skip
    """E-mail the client a link to the invoice."""
    view = documents.send(policy.current_actor(request), invoice_id, email=payload.email, lang=payload.language,
                          lock=_lock(if_match))  # fmt: skip
    return _invoice(view, response)


def _pdf(name: str, body: bytes) -> HttpResponse:
    response = HttpResponse(body, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{re.sub(r"[^A-Za-z0-9._-]", "_", name)}.pdf"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/invoices/{invoice_id}/pdf", openapi_extra=PDF_RESPONSE)
@policy.permission(READ)
def invoice_pdf(request: HttpRequest, invoice_id: uuid.UUID, lang: Language = "en") -> HttpResponse:
    return _pdf(*documents.invoice_file(policy.current_actor(request), invoice_id, lang))


@public_router.get("/public/invoices/{token}", openapi_extra=PDF_RESPONSE)
@policy.public()
def public_invoice(request: HttpRequest, token: str, lang: Language = "en") -> HttpResponse:
    """The client's link from the e-mail. The token is the only credential."""
    response = _pdf(*documents.public_file(token, lang))
    response["Referrer-Policy"] = "no-referrer"
    return response
