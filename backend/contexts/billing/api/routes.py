"""Billing API (S1.7): invoice runs, invoices and their PDF, credit notes, payments, and what clients owe. Thin: the
application layer holds the rules (L-13, L-14, SOD-5, N-5 to N-7, N-9)."""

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

from ..application import credits, documents, einvoices, invoices, payments, runs
from ..policies import CREDIT, DRAFT, ISSUE, PAYMENTS, PAYMENTS_READ, READ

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
    kind: Literal["schedule", "retainer", "overage", "time", "expense", "manual"]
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
    legal_entity_id: uuid.UUID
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
    paid_minor: int
    credited_minor: int
    owed_minor: int
    issue_date: date | None
    due_date: date | None
    days_late: int
    issues: list[Literal["no_lines", "missing_tax_code", "no_fx_rate", "no_client_details"]]
    needs_second_person: bool
    einvoice: Literal["", "waiting", "sent", "accepted", "rejected"]
    version: int


class PaidPartOut(Schema):
    payment_id: uuid.UUID
    received_on: date
    reference: str
    amount_minor: int


class CreditNoteOut(Schema):
    id: uuid.UUID
    number: str
    issue_date: date
    reason: str
    bill_again: bool
    total_minor: int


class InvoiceOut(InvoiceRowOut):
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
    payments: list[PaidPartOut]
    credit_notes: list[CreditNoteOut]
    can_credit: bool
    can_pay: bool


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
    reminder: bool = False  # of what is still owed


class CreditLineIn(Schema):
    line_id: uuid.UUID
    amount_minor: int = Field(..., ge=0, le=10**15)  # including tax


class CreditNoteIn(Schema):
    reason: str = Field(..., max_length=300)
    lines: list[CreditLineIn] | None = Field(None, max_length=invoices.MAX_LINES)  # none: the whole invoice
    bill_again: bool = False  # the whole invoice: a later run bills its work again
    today: date | None = None


class AllocationIn(Schema):
    invoice_id: uuid.UUID
    amount_minor: int = Field(..., gt=0, le=10**15)


class AllocationOut(Schema):
    invoice_id: uuid.UUID
    number: str
    amount_minor: int


class PaymentIn(Schema):
    company_id: uuid.UUID
    legal_entity_id: uuid.UUID | None = None
    currency: str = Field(..., max_length=3)
    amount_minor: int = Field(..., gt=0, le=10**15)
    received_on: date
    method: Literal["transfer", "cheque", "cash", "card", "wallet", "other"] = "transfer"
    reference: str = Field(..., max_length=80)
    note: str = Field("", max_length=300)
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=500)


class AllocationsIn(Schema):
    allocations: list[AllocationIn] = Field(..., max_length=500)


class PaymentCancelIn(Schema):
    reason: str = Field(..., max_length=300)


class PaymentOut(Schema):
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    currency: str
    amount_minor: int
    left_minor: int
    received_on: date
    method: Literal["transfer", "cheque", "cash", "card", "wallet", "other"]
    reference: str
    note: str
    void_reason: str
    version: int
    allocations: list[AllocationOut]
    can_manage: bool


class ReceivableOut(Schema):
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    currency: str
    buckets_minor: list[int]
    owed_minor: int
    credit_minor: int


class RunExceptionOut(Schema):
    code: Literal[
        "unapproved_time",
        "time_without_rate",
        "currency_mismatch",
        "overage_without_terms",
        "closed_agreement",
        "unapproved_expense",
        "expense_currency",
    ]
    agreement_id: uuid.UUID
    agreement_number: str
    agreement_name: str
    company_name_en: str
    company_name_ar: str
    minutes: int
    amount_minor: int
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


class EInvoiceProfileIn(Schema):
    enabled: bool = True
    activity_code: str = Field(..., max_length=4)
    item_code: str = Field(..., max_length=60)
    branch: str = Field("0", max_length=20)
    governorate: str = Field(..., max_length=100)
    city: str = Field(..., max_length=100)
    street: str = Field(..., max_length=200)
    building: str = Field(..., max_length=100)


class EInvoiceProfileOut(EInvoiceProfileIn):
    legal_entity_id: uuid.UUID


class ClientTaxDetails(Schema):
    kind: Literal["B", "P", "F"] = "B"  # a business in Egypt, a person in Egypt, or a foreigner
    country: str = Field("EG", max_length=2)
    governorate: str = Field(..., max_length=100)
    city: str = Field(..., max_length=100)
    street: str = Field(..., max_length=200)
    building: str = Field(..., max_length=100)


class EInvoiceOut(Schema):
    id: uuid.UUID
    number: str
    status: Literal["waiting", "sent", "accepted", "rejected"]
    authority_id: str
    errors: list[str]
    created_at: datetime
    decided_at: datetime | None
    can_record: bool
    can_retry: bool


class RegistrationOut(Schema):
    client_tax_id: str  # kept on the client
    client: ClientTaxDetails | None
    submissions: list[EInvoiceOut]


class EInvoiceAnswerIn(Schema):
    """What the tax authority answered: its id for an accepted document, or why it was rejected."""

    authority_id: str = Field("", max_length=40)
    errors: str = Field("", max_length=1000)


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
    status: QueryEx[Literal["", "draft", "issued", "void", "unpaid", "late", "paid"], P(alias="filter[status]")] = "",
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
    """E-mail the client a link to the invoice, or a reminder of what they still owe."""
    view = documents.send(policy.current_actor(request), invoice_id, email=payload.email, lang=payload.language,
                          lock=_lock(if_match), reminder=payload.reminder)  # fmt: skip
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


@router.post("/invoices/{invoice_id}/credit-notes", response={201: InvoiceOut})
@policy.permission(CREDIT)
def create_credit_note(
    request: HttpRequest, response: HttpResponse, invoice_id: uuid.UUID, payload: CreditNoteIn,
    if_match: IfMatch = None,
) -> Status[InvoiceOut]:  # fmt: skip
    """N-9: take back part of an issued invoice, or all of it; never more than what is still owed."""
    lines = None if payload.lines is None else [li.model_dump() for li in payload.lines]
    view = credits.credit(policy.current_actor(request), invoice_id, reason=payload.reason, lines=lines,
                          bill_again=payload.bill_again, day=payload.today, lock=_lock(if_match))  # fmt: skip
    return Status(201, _invoice(view, response))


@router.get("/credit-notes/{credit_note_id}/pdf", openapi_extra=PDF_RESPONSE)
@policy.permission(READ)
def credit_note_pdf(request: HttpRequest, credit_note_id: uuid.UUID, lang: Language = "en") -> HttpResponse:
    return _pdf(*documents.credit_file(policy.current_actor(request), credit_note_id, lang))


# e-invoicing (N-8) ------------------------------------------------------------------------------------------------


def _registration(view: einvoices.RegistrationView) -> RegistrationOut:
    return RegistrationOut.model_validate(asdict(view))


@router.get("/finance/e-invoicing", response=list[EInvoiceProfileOut])
@policy.permission(SETTINGS, DRAFT)
def list_einvoicing(request: HttpRequest) -> list[EInvoiceProfileOut]:
    return [EInvoiceProfileOut.model_validate(asdict(p)) for p in einvoices.list_profiles()]


@router.put("/finance/e-invoicing/{legal_entity_id}", response=EInvoiceProfileOut)
@policy.permission(SETTINGS)
def put_einvoicing(request: HttpRequest, legal_entity_id: uuid.UUID, payload: EInvoiceProfileIn) -> EInvoiceProfileOut:
    """While it is on, every invoice this company issues is registered with the Egyptian Tax Authority."""
    view = einvoices.save_profile(policy.current_actor(request), legal_entity_id, payload.model_dump())
    return EInvoiceProfileOut.model_validate(asdict(view))


@router.get("/invoices/{invoice_id}/e-invoices", response=RegistrationOut)
@policy.permission(READ)
def get_registration(request: HttpRequest, invoice_id: uuid.UUID) -> RegistrationOut:
    return _registration(einvoices.registration(policy.current_actor(request), invoice_id))


@router.put("/invoices/{invoice_id}/client-tax-details", response=RegistrationOut)
@policy.permission(DRAFT)
def put_client_details(request: HttpRequest, invoice_id: uuid.UUID, payload: ClientTaxDetails) -> RegistrationOut:
    """The client's address for e-invoices, on this and later documents."""
    actor = policy.current_actor(request)
    return _registration(einvoices.save_client_address(actor, invoice_id, payload.model_dump()))


@router.get("/e-invoices/{einvoice_id}/document", response=dict[str, Any])
@policy.permission(READ)
def einvoice_document(request: HttpRequest, response: HttpResponse, einvoice_id: uuid.UUID) -> dict[str, Any]:
    """The document in the tax authority's format, without its signature."""
    name, body = einvoices.document(policy.current_actor(request), einvoice_id)
    response["Content-Disposition"] = f'attachment; filename="{re.sub(r"[^A-Za-z0-9._-]", "_", name)}.json"'
    return body


@router.post("/e-invoices/{einvoice_id}/answer", response=RegistrationOut)
@policy.permission(ISSUE)
def answer_einvoice(request: HttpRequest, einvoice_id: uuid.UUID, payload: EInvoiceAnswerIn) -> RegistrationOut:
    """Without a provider: record what the tax authority answered."""
    view = einvoices.record(policy.current_actor(request), einvoice_id, **payload.model_dump())
    return _registration(view)


@router.post("/e-invoices/{einvoice_id}/retry", response=RegistrationOut)
@policy.permission(ISSUE)
def retry_einvoice(request: HttpRequest, einvoice_id: uuid.UUID) -> RegistrationOut:
    """N-8: submit a rejected document again."""
    return _registration(einvoices.retry(policy.current_actor(request), einvoice_id))


# payments ---------------------------------------------------------------------------------------------------------


def _payment(view: payments.PaymentView, response: HttpResponse) -> PaymentOut:
    response["ETag"] = f'"{view.version}"'
    return PaymentOut.model_validate(asdict(view))


@router.get("/receivables", response=list[ReceivableOut])
@policy.permission(PAYMENTS_READ)
def list_receivables(request: HttpRequest) -> list[ReceivableOut]:
    """What each client owes, by how late it is, and their unused credit."""
    return [ReceivableOut.model_validate(asdict(r)) for r in payments.receivables(policy.current_actor(request))]


@router.get("/payments", response=list[PaymentOut])
@policy.permission(PAYMENTS_READ)
def list_payments(
    request: HttpRequest, company: QueryEx[uuid.UUID | None, P(alias="filter[company]")] = None
) -> list[PaymentOut]:
    rows = payments.list_payments(policy.current_actor(request), company_id=company)
    return [PaymentOut.model_validate(asdict(r)) for r in rows]


@router.post("/payments", response={201: PaymentOut})
@policy.permission(PAYMENTS)
def record_payment(request: HttpRequest, response: HttpResponse, payload: PaymentIn) -> Status[PaymentOut]:
    """Money received. Its reference is unique per client, so the same transfer is recorded once (L-14)."""
    return Status(201, _payment(payments.record(policy.current_actor(request), payload.model_dump()), response))


@router.get("/payments/{payment_id}", response=PaymentOut)
@policy.permission(PAYMENTS_READ)
def get_payment(request: HttpRequest, response: HttpResponse, payment_id: uuid.UUID) -> PaymentOut:
    return _payment(payments.get_payment(policy.current_actor(request), payment_id), response)


@router.put("/payments/{payment_id}/allocations", response=PaymentOut)
@policy.permission(PAYMENTS)
def allocate_payment(
    request: HttpRequest, response: HttpResponse, payment_id: uuid.UUID, payload: AllocationsIn,
    if_match: IfMatch = None,
) -> PaymentOut:  # fmt: skip
    """Set which invoices the payment settles, and with how much each (L-14)."""
    wanted = [a.model_dump() for a in payload.allocations]
    return _payment(
        payments.allocate(policy.current_actor(request), payment_id, wanted, lock=_lock(if_match)), response
    )


@router.post("/payments/{payment_id}/cancel", response=PaymentOut)
@policy.permission(PAYMENTS)
def cancel_payment(
    request: HttpRequest, response: HttpResponse, payment_id: uuid.UUID, payload: PaymentCancelIn,
    if_match: IfMatch = None,
) -> PaymentOut:  # fmt: skip
    """A payment recorded by mistake, or returned by the bank. Its invoices are owed again."""
    view = payments.cancel(policy.current_actor(request), payment_id, reason=payload.reason, lock=_lock(if_match))
    return _payment(view, response)


@public_router.get("/public/invoices/{token}", openapi_extra=PDF_RESPONSE)
@policy.public()
def public_invoice(request: HttpRequest, token: str, lang: Language = "en") -> HttpResponse:
    """The client's link from the e-mail. The token is the only credential."""
    response = _pdf(*documents.public_file(token, lang))
    response["Referrer-Policy"] = "no-referrer"
    return response
