"""Registering invoices and credit notes with the tax authority (FR-FIN-04; N-8).

While e-invoicing is on for a legal entity, every document it issues gets a submission in the same transaction. The
provider's worker submits it; without a provider, finance registers it with the authority and records the answer. An
invoice goes to the client only once it is accepted. After a rejection, correct the client's details and submit again,
or credit the invoice and bill it again when the invoice itself is wrong.
"""

import re
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from contexts.finance.application import fx
from contexts.finance.application import setup as finance
from contexts.iam.policy import Actor, can, scope_filter
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain import eta
from ..infrastructure.einvoicing import Outcome, provider
from ..infrastructure.models import ClientTaxAddress, CreditNote, EInvoice, EInvoiceProfile, Invoice
from ..policies import DRAFT, ISSUE, READ

PROFILE = ("activity_code", "item_code", "branch", "governorate", "city", "street", "building")
ADDRESS = ("governorate", "city", "street", "building")
AUTHORITY_ID = re.compile(r"[0-9A-Z]{20,40}")


def _invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


def _required(data: Mapping[str, Any], names: Sequence[str]) -> dict[str, str]:
    values = {n: str(data.get(n) or "").strip() for n in names}
    missing = [(n, "required") for n, v in values.items() if not v]
    if missing:
        raise _invalid(*missing)
    return values


# settings ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProfileView:
    legal_entity_id: uuid.UUID
    enabled: bool
    activity_code: str
    item_code: str
    branch: str
    governorate: str
    city: str
    street: str
    building: str


def list_profiles() -> list[ProfileView]:
    return [
        ProfileView(p.legal_entity_id, p.enabled, *(getattr(p, n) for n in PROFILE))
        for p in EInvoiceProfile.objects.order_by("id")
    ]


@transaction.atomic
def save_profile(actor: Actor, legal_entity_id: uuid.UUID, data: Mapping[str, Any]) -> ProfileView:
    entity = finance.active_entity(legal_entity_id)
    if (entity.country, entity.base_currency) != ("EG", "EGP"):
        raise _invalid(("legal_entity_id", "egypt_only"))
    if not entity.tax_registration:
        raise _invalid(("legal_entity_id", "tax_registration_required"))
    values = _required(data, PROFILE)
    if not re.fullmatch(r"\d{4}", values["activity_code"]):
        raise _invalid(("activity_code", "invalid"))
    enabled = bool(data.get("enabled"))
    EInvoiceProfile.objects.update_or_create(legal_entity_id=entity.id, defaults={**values, "enabled": enabled})
    audit.record("billing.einvoicing.updated", "legal_entity", entity.id, {"enabled": enabled},
                 actor_id=actor.identity_id)  # fmt: skip
    return next(p for p in list_profiles() if p.legal_entity_id == entity.id)


@dataclass(frozen=True)
class ClientAddressView:
    kind: str
    country: str
    governorate: str
    city: str
    street: str
    building: str


def client_address(company_id: uuid.UUID) -> ClientAddressView | None:
    a = ClientTaxAddress.objects.filter(company_id=company_id).first()
    return ClientAddressView(a.kind, a.country, *(getattr(a, n) for n in ADDRESS)) if a else None


@transaction.atomic
def save_client_address(actor: Actor, invoice_id: uuid.UUID, data: Mapping[str, Any]) -> "RegistrationView":
    """The address of an invoice's client, for this and later documents."""
    invoice = _invoice(actor, DRAFT, invoice_id)
    values = _required(data, ADDRESS)
    kind, country = data["kind"], str(data["country"]).upper()
    if not re.fullmatch(r"[A-Z]{2}", country) or (kind == "F") == (country == "EG"):
        raise _invalid(("country", "invalid_country"))
    ClientTaxAddress.objects.update_or_create(
        company_id=invoice.company_id, defaults={**values, "kind": kind, "country": country}
    )
    audit.record("billing.client_address.updated", "company", invoice.company_id, {}, actor_id=actor.identity_id)
    return registration(actor, invoice.id)


def not_ready(invoices: Collection[Invoice]) -> set[uuid.UUID]:
    """Drafts that could not be registered: their client's tax number or address is missing."""
    drafts = [i for i in invoices if i.status == "draft"]
    entities = set(EInvoiceProfile.objects.filter(
        enabled=True, legal_entity__in={i.legal_entity_id for i in drafts}
    ).values_list("legal_entity_id", flat=True)) if drafts else set()  # fmt: skip
    drafts = [i for i in drafts if i.legal_entity_id in entities]
    if not drafts:
        return set()
    known = set(ClientTaxAddress.objects.filter(
        company__in={i.company_id for i in drafts}
    ).values_list("company_id", flat=True))  # fmt: skip
    return {i.id for i in drafts if i.company_id not in known or not i.company.tax_id}


# documents --------------------------------------------------------------------------------------------------------


def _items(invoice: Invoice, note: CreditNote | None) -> list[eta.Item]:
    one = Decimal(10) ** fx.minor_digits(invoice.currency)
    if note is None:
        return [
            eta.Item(li.description_ar or li.description_en, li.unit, li.quantity, li.unit_price_minor / one,
                     li.net_minor / one, li.tax_bp)
            for li in invoice.lines.order_by("position", "id") if li.net_minor
        ]  # fmt: skip
    return [
        eta.Item(p.invoice_line.description_ar or p.invoice_line.description_en, "item", Decimal(1), p.net_minor / one,
                 p.net_minor / one, p.invoice_line.tax_bp)
        for p in note.lines.select_related("invoice_line").order_by("invoice_line__position", "id")
    ]  # fmt: skip


def _document(invoice: Invoice, note: CreditNote | None, profile: EInvoiceProfile, accepted: str) -> dict[str, Any]:
    """From what the issued document says, with the client's address as it is now."""
    seller, buyer = invoice.parties["seller"], invoice.parties["buyer"]
    address = ClientTaxAddress.objects.get(company_id=invoice.company_id)
    return eta.build(
        kind="c" if note else "i", number=note.number if note else invoice.number,
        issued_at=note.created_at if note else invoice.issued_at or clock.now(),
        activity=profile.activity_code, item_code=profile.item_code,
        seller=eta.Party("B", seller["tax_id"], seller["name_ar"] or seller["name_en"],
                         eta.Address("EG", *(getattr(profile, n) for n in ADDRESS)), profile.branch),
        buyer=eta.Party(address.kind, buyer["tax_id"], buyer["name_ar"] or buyer["name_en"],
                        eta.Address(address.country, *(getattr(address, n) for n in ADDRESS))),
        currency=invoice.currency, rate=invoice.fx_rate or Decimal(1), items=_items(invoice, note),
        references=[accepted] if note else (),
    )  # fmt: skip


def _open(invoice: Invoice, note: CreditNote | None = None, accepted: str = "") -> EInvoice:
    profile = EInvoiceProfile.objects.get(legal_entity_id=invoice.legal_entity_id)
    row = EInvoice(invoice=invoice, credit_note=note, document=_document(invoice, note, profile, accepted))
    row.save(force_insert=True)
    if provider() is not None:
        outbox.emit("billing.einvoice_waiting", {"einvoice_id": str(row.id)})
    return row


def register_invoice(invoice: Invoice) -> None:
    """When an invoice is issued, in the same transaction."""
    if EInvoiceProfile.objects.filter(legal_entity_id=invoice.legal_entity_id, enabled=True).exists():
        _open(invoice)


def register_credits(invoice: Invoice) -> None:
    """The authority takes credit notes of invoices it accepted: at once, or when it accepts the invoice."""
    accepted = EInvoice.objects.filter(invoice=invoice, credit_note=None, status="accepted").first()
    if accepted:
        for note in CreditNote.objects.filter(invoice=invoice, einvoices=None).order_by("created_at", "id"):
            _open(invoice, note, accepted.authority_id)


# submissions ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class EInvoiceView:
    id: uuid.UUID
    number: str
    status: str
    authority_id: str
    errors: list[str]
    created_at: datetime
    decided_at: datetime | None
    can_record: bool  # by hand, without a provider
    can_retry: bool


def status_of(invoice_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = EInvoice.objects.filter(invoice__in=invoice_ids, credit_note=None).order_by("created_at", "id")
    return dict(rows.values_list("invoice_id", "status"))


def rejected(actor: Actor) -> int:
    """Issued invoices one can read whose latest e-invoice the authority rejected (they need a correction)."""
    ids = list(Invoice.objects.filter(scope_filter(actor, READ, Invoice), status="issued").values_list("id", flat=True))
    return sum(1 for status in status_of(ids).values() if status == "rejected")


def accepted_id(invoice: Invoice, note: CreditNote | None = None) -> str | None:
    """The authority's id of a document; "" when it needs none, None while it is not accepted."""
    rows = EInvoice.objects.filter(invoice=invoice, credit_note=note)
    if note is None and not rows.exists():
        return ""
    if note is not None and not EInvoice.objects.filter(invoice=invoice).exists():
        return ""
    return rows.filter(status="accepted").values_list("authority_id", flat=True).first()


def _invoice(actor: Actor, permission: str, invoice_id: uuid.UUID) -> Invoice:
    invoice = Invoice.objects.filter(id=invoice_id).first()
    if invoice is None or not can(actor, permission, invoice):
        raise Problem("not_found")
    return invoice


@dataclass(frozen=True)
class RegistrationView:
    client_tax_id: str
    client: ClientAddressView | None
    submissions: list[EInvoiceView]  # newest first: the invoice's and those of its credit notes


def registration(actor: Actor, invoice_id: uuid.UUID) -> RegistrationView:
    invoice = _invoice(actor, READ, invoice_id)
    return RegistrationView(invoice.company.tax_id, client_address(invoice.company_id), _history(actor, invoice))


def _history(actor: Actor, invoice: Invoice) -> list[EInvoiceView]:
    rows = list(invoice.einvoices.select_related("credit_note").order_by("-created_at", "-id"))
    may, by_hand = can(actor, ISSUE, invoice), provider() is None
    live = {r.credit_note_id for r in rows if r.status != "rejected"}
    out, seen = [], set()
    for r in rows:
        latest = r.credit_note_id not in seen
        seen.add(r.credit_note_id)
        out.append(EInvoiceView(
            r.id, r.credit_note.number if r.credit_note else invoice.number, r.status, r.authority_id, r.errors,
            r.created_at, r.decided_at, may and by_hand and r.status == "waiting",
            may and latest and r.credit_note_id not in live,
        ))  # fmt: skip
    return out


def _locked(actor: Actor, permission: str, einvoice_id: uuid.UUID) -> EInvoice:
    row = EInvoice.objects.select_for_update(of=("self",)).select_related("invoice").filter(id=einvoice_id).first()
    if row is None or not can(actor, permission, row.invoice):
        raise Problem("not_found")
    return row


def document(actor: Actor, einvoice_id: uuid.UUID) -> tuple[str, dict[str, Any]]:
    row = EInvoice.objects.select_related("invoice").filter(id=einvoice_id).first()
    if row is None or not can(actor, READ, row.invoice):
        raise Problem("not_found")
    return row.document["internalID"], row.document


def _decide(row: EInvoice, outcome: Outcome) -> None:
    row.status, row.reference = outcome.status, outcome.reference or row.reference
    if outcome.status != "sent":
        row.authority_id, row.errors, row.decided_at = outcome.authority_id, outcome.errors, clock.now()
    row.save()
    if outcome.status == "accepted" and row.credit_note_id is None:
        register_credits(row.invoice)
    if outcome.status == "rejected" and provider() is not None:  # by hand, the person knows
        outbox.emit("billing.einvoice_rejected", {
            "invoice_id": str(row.invoice_id), "number": row.document["internalID"],
            "issued_by": str(row.invoice.issued_by_id),
        })  # fmt: skip


@transaction.atomic
def record(actor: Actor, einvoice_id: uuid.UUID, *, authority_id: str, errors: str) -> RegistrationView:
    """What the authority answered, when a person registered the document there."""
    row = _locked(actor, ISSUE, einvoice_id)
    if row.status != "waiting" or provider() is not None:
        raise Problem("state.invalid_transition", "This submission is not waiting for an answer.")
    authority_id, errors = authority_id.strip().upper(), errors.strip()
    if bool(authority_id) == bool(errors):
        raise _invalid(("authority_id", "required"))
    if authority_id and not AUTHORITY_ID.fullmatch(authority_id):
        raise _invalid(("authority_id", "invalid"))
    outcome = (
        Outcome("accepted", authority_id=authority_id) if authority_id else Outcome("rejected", errors=[errors[:1000]])
    )
    _decide(row, outcome)
    audit.record(f"billing.einvoice.{row.status}", "invoice", row.invoice_id, {"authority_id": authority_id},
                 actor_id=actor.identity_id)  # fmt: skip
    return registration(actor, row.invoice_id)


@transaction.atomic
def retry(actor: Actor, einvoice_id: uuid.UUID) -> RegistrationView:
    """N-8: submit a rejected document again, as a new submission. Asking twice submits it once."""
    row = _locked(actor, ISSUE, einvoice_id)
    if row.status != "rejected":
        raise Problem("state.invalid_transition", "Only a rejected document is submitted again.")
    invoice, note = Invoice.objects.select_for_update().get(id=row.invoice_id), row.credit_note
    if not EInvoice.objects.filter(invoice=invoice, credit_note=note).exclude(status="rejected").exists():
        _open(invoice, note, accepted_id(invoice) or "")
        audit.record("billing.einvoice.resubmitted", "invoice", invoice.id, {}, actor_id=actor.identity_id)
    return registration(actor, invoice.id)


def submit(einvoice_id: uuid.UUID) -> str:
    """Worker side: submit it once, then ask for the outcome. Answers with the status it reached."""
    row = EInvoice.objects.select_for_update(of=("self",)).select_related("invoice").get(id=einvoice_id)
    service = provider()
    if service is not None and row.status == "waiting":
        _decide(row, service.submit(str(row.id), row.document))
    elif service is not None and row.status == "sent":
        _decide(row, service.status(row.reference))
    return row.status
