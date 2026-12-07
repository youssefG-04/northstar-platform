"""The invoice PDF in Arabic and English, kept as first produced once issued (ADR-0030), and the link that lets a client
download it without signing in (until the client portal, S1.9)."""

import base64
import hashlib
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from contexts.commercial.application.documents import UNIT_LABELS, day, money, number, percent, render_document
from contexts.iam.policy import Actor, can, scope_filter
from kernel import audit, clock
from kernel.emails import send_templated
from kernel.problems import Problem
from kernel.tenancy import require_organization_id, tenant_context

from ..infrastructure.models import CreditDocument, CreditNote, Invoice, InvoiceDocument
from ..policies import ISSUE, READ
from . import einvoices
from .balances import settled
from .invoices import InvoiceView, _locked, _parties, _touch, get_invoice, invalid

Language = Literal["en", "ar"]
LINK_DAYS = 90
LABELS = {
    "en": {"invoice": "Tax invoice", "draft": "Draft invoice", "due": "Due", "agreement": "Agreement",
           "authority": "Registered with the Egyptian Tax Authority: {id}",
           "credit": "Credit note", "for": "For invoice", "credited": "Total credited",
           "rate": "Exchange rate: 1 {currency} = {rate} {base} ({source}, {date}). Total in {base}: {total}."},
    "ar": {"invoice": "فاتورة ضريبية", "draft": "مسودة فاتورة", "due": "تاريخ الاستحقاق", "agreement": "الاتفاقية",
           "authority": "مسجلة لدى مصلحة الضرائب المصرية: {id}",
           "credit": "إشعار دائن", "for": "للفاتورة", "credited": "إجمالي المبلغ المخصوم",
           "rate": "سعر الصرف: 1 {currency} = {rate} {base} ({source}، {date}). الإجمالي بعملة {base}: {total}."},
}  # fmt: skip


def _pick(lang: str, values: dict[str, str], name: str = "name") -> str:
    first, second = (f"{name}_ar", f"{name}_en") if lang == "ar" else (f"{name}_en", f"{name}_ar")
    return values.get(first) or values.get(second) or ""


def _produce(i: Invoice, lang: Language, authority_id: str = "") -> bytes:
    t, parties = LABELS[lang], i.parties or _parties(i)
    seller, buyer = parties["seller"], parties["buyer"]
    lines = list(i.lines.order_by("position", "id"))
    taxes: dict[int, int] = {}
    for li in lines:
        taxes[li.tax_bp] = taxes.get(li.tax_bp, 0) + li.tax_minor
    note = ""
    if i.status == "issued" and i.currency != i.base_currency and i.fx_rate and i.base_total_minor is not None:
        note = t["rate"].format(currency=i.currency, base=i.base_currency, rate=number(i.fx_rate, lang),
                                source=i.fx_source, date=day(i.fx_date, lang),
                                total=money(i.base_total_minor, i.base_currency, lang))  # fmt: skip
    return render_document(t["invoice"] if i.status == "issued" else t["draft"], lang, {
        "number": i.number, "entity_name": _pick(lang, seller), "entity_address": seller["address"],
        "tax_registration": seller["tax_id"], "client": _pick(lang, buyer), "client_tax_id": buyer["tax_id"],
        "issue_date": day(i.issue_date, lang), "valid_until": day(i.due_date, lang), "valid_label": t["due"],
        "title": f"{t['agreement']}: {i.agreement.number}",
        "lines": [{
            "description": _pick(lang, {"d_en": li.description_en, "d_ar": li.description_ar}, "d"),
            "quantity": number(li.quantity, lang), "unit": UNIT_LABELS[lang].get(li.unit, ""),
            "price": money(li.net_minor if li.tax_included else li.unit_price_minor, i.currency, lang), "discount": "",
            "tax": percent(li.tax_bp, lang), "total": money(li.total_minor, i.currency, lang),
        } for li in lines],
        "subtotal": money(i.net_minor, i.currency, lang), "discount": "",
        "taxes": [{"rate": percent(r, lang), "amount": money(a, i.currency, lang)} for r, a in sorted(taxes.items())],
        "total": money(i.total_minor, i.currency, lang), "payment_terms": note,
        "terms": t["authority"].format(id=authority_id) if authority_id else "",
    })  # fmt: skip


def _pdf(invoice: Invoice, lang: Language) -> tuple[str, bytes]:
    if invoice.status != "issued":
        return "draft", _produce(invoice, lang)
    kept = InvoiceDocument.objects.filter(invoice=invoice, language=lang).first()
    if kept is None:
        registered = einvoices.accepted_id(invoice)
        content = _produce(invoice, lang, registered or "")
        if registered is None:  # kept once the tax authority has accepted it, with its number
            return invoice.number, content
        kept, _ = InvoiceDocument.objects.get_or_create(invoice=invoice, language=lang, defaults={"content": content})
    return invoice.number, bytes(kept.content)


def invoice_file(actor: Actor, invoice_id: uuid.UUID, lang: Language) -> tuple[str, bytes]:
    invoice = Invoice.objects.filter(scope_filter(actor, READ, Invoice), id=invoice_id).first()
    if invoice is None:
        raise Problem("not_found")
    return _pdf(invoice, lang)


def _produce_credit(note: CreditNote, lang: Language, authority_id: str) -> bytes:
    i, t = note.invoice, LABELS[lang]
    seller, buyer = i.parties["seller"], i.parties["buyer"]
    taxes: dict[int, int] = {}
    lines = []
    for part in note.lines.select_related("invoice_line").order_by("invoice_line__position", "id"):
        li = part.invoice_line
        taxes[li.tax_bp] = taxes.get(li.tax_bp, 0) + part.tax_minor
        lines.append({
            "description": _pick(lang, {"d_en": li.description_en, "d_ar": li.description_ar}, "d"),
            "quantity": number(Decimal(1), lang), "unit": "", "price": money(part.net_minor, i.currency, lang),
            "discount": "", "tax": percent(li.tax_bp, lang), "total": money(part.total_minor, i.currency, lang),
        })  # fmt: skip
    return render_document(t["credit"], lang, {
        "number": note.number, "entity_name": _pick(lang, seller), "entity_address": seller["address"],
        "tax_registration": seller["tax_id"], "client": _pick(lang, buyer), "client_tax_id": buyer["tax_id"],
        "issue_date": day(note.issue_date, lang), "title": f"{t['for']}: {i.number}", "lines": lines,
        "subtotal": money(note.net_minor, i.currency, lang), "discount": "",
        "taxes": [{"rate": percent(r, lang), "amount": money(a, i.currency, lang)} for r, a in sorted(taxes.items())],
        "total": money(note.total_minor, i.currency, lang), "total_label": t["credited"],
        "payment_terms": note.reason,
        "terms": t["authority"].format(id=authority_id) if authority_id else "",
    })  # fmt: skip


def credit_file(actor: Actor, credit_note_id: uuid.UUID, lang: Language) -> tuple[str, bytes]:
    note = CreditNote.objects.filter(id=credit_note_id).select_related("invoice").first()
    if note is None or not can(actor, READ, note.invoice):
        raise Problem("not_found")
    kept = CreditDocument.objects.filter(credit_note=note, language=lang).first()
    if kept is None:
        registered = einvoices.accepted_id(note.invoice, note)
        content = _produce_credit(note, lang, registered or "")
        if registered is None:
            return note.number, content
        kept, _ = CreditDocument.objects.get_or_create(credit_note=note, language=lang, defaults={"content": content})
    return note.number, bytes(kept.content)


# the client's link ------------------------------------------------------------------------------------------------


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@transaction.atomic
def send(
    actor: Actor, invoice_id: uuid.UUID, *, email: str, lang: Language, lock: int | None, reminder: bool = False
) -> InvoiceView:
    """E-mail the client a link to the PDF, or remind them of what is owed. A new link replaces the earlier one."""
    invoice = _locked(actor, ISSUE, invoice_id, lock)
    if invoice.status != "issued":
        raise Problem("state.invalid_transition", "Issue the invoice before sending it.")
    if einvoices.accepted_id(invoice) is None:
        raise Problem("state.invalid_transition", "Send it once the tax authority has accepted it.",
                      extra={"rule": "N-8"})  # fmt: skip
    owed = invoice.total_minor - settled([invoice.id])[invoice.id].total
    if reminder and not owed:
        raise Problem("state.invalid_transition", "Nothing is owed on this invoice.")
    address = email.strip()
    try:
        validate_email(address)
    except ValidationError:
        raise invalid(("email", "invalid_email")) from None
    raw = require_organization_id().bytes + secrets.token_bytes(32)
    token = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    invoice.link_hash, invoice.link_expires_at = _hash(token), clock.now() + timedelta(days=LINK_DAYS)
    invoice.sent_to, invoice.sent_at = address, clock.now()
    _touch(invoice)
    link = f"{settings.NS_FRONTEND_URL.rstrip('/')}/api/v1/public/invoices/{token}?lang={lang}"
    seller = _pick(lang, invoice.parties["seller"])
    send_templated([address], "billing_reminder" if reminder else "billing_invoice",
                   {"link": link, "number": invoice.number, "seller": seller, "due": day(invoice.due_date, lang),
                    "owed": money(owed, invoice.currency, lang)}, lang)  # fmt: skip
    audit.record(
        "billing.invoice.reminded" if reminder else "billing.invoice.sent",
        "invoice",
        invoice.id,
        {"to": address},
        actor_id=actor.identity_id,
    )
    return get_invoice(actor, invoice.id)


def public_file(token: str, lang: Language) -> tuple[str, bytes]:
    """Unknown, malformed and expired links all answer the same."""
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        if len(raw) != 48:
            raise ValueError
        organization_id = uuid.UUID(bytes=raw[:16])
    except (ValueError, TypeError):
        raise Problem("not_found") from None
    with tenant_context(organization_id):
        invoice = Invoice.objects.filter(link_hash=_hash(token), link_expires_at__gt=clock.now()).first()
        if invoice is None:
            raise Problem("not_found")
        return _pdf(invoice, lang)
