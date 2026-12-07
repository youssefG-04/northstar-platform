"""The invoice PDF in Arabic and English, kept as first produced once issued (ADR-0030), and the link that lets a client
download it without signing in (until the client portal, S1.9)."""

import base64
import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Literal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from contexts.commercial.application.documents import UNIT_LABELS, day, money, number, percent, render_document
from contexts.iam.policy import Actor, scope_filter
from kernel import audit, clock
from kernel.emails import send_templated
from kernel.problems import Problem
from kernel.tenancy import require_organization_id, tenant_context

from ..infrastructure.models import Invoice, InvoiceDocument
from ..policies import ISSUE, READ
from .invoices import InvoiceView, _locked, _parties, _touch, get_invoice, invalid

Language = Literal["en", "ar"]
LINK_DAYS = 90
LABELS = {
    "en": {"invoice": "Tax invoice", "draft": "Draft invoice", "due": "Due", "agreement": "Agreement",
           "rate": "Exchange rate: 1 {currency} = {rate} {base} ({source}, {date}). Total in {base}: {total}."},
    "ar": {"invoice": "فاتورة ضريبية", "draft": "مسودة فاتورة", "due": "تاريخ الاستحقاق", "agreement": "الاتفاقية",
           "rate": "سعر الصرف: 1 {currency} = {rate} {base} ({source}، {date}). الإجمالي بعملة {base}: {total}."},
}  # fmt: skip


def _pick(lang: str, values: dict[str, str], name: str = "name") -> str:
    first, second = (f"{name}_ar", f"{name}_en") if lang == "ar" else (f"{name}_en", f"{name}_ar")
    return values.get(first) or values.get(second) or ""


def _produce(i: Invoice, lang: Language) -> bytes:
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
        "total": money(i.total_minor, i.currency, lang), "payment_terms": note, "terms": "",
    })  # fmt: skip


def _pdf(invoice: Invoice, lang: Language) -> tuple[str, bytes]:
    if invoice.status != "issued":
        return "draft", _produce(invoice, lang)
    kept = InvoiceDocument.objects.filter(invoice=invoice, language=lang).first()
    if kept is None:
        kept, _ = InvoiceDocument.objects.get_or_create(
            invoice=invoice, language=lang, defaults={"content": _produce(invoice, lang)}
        )
    return invoice.number, bytes(kept.content)


def invoice_file(actor: Actor, invoice_id: uuid.UUID, lang: Language) -> tuple[str, bytes]:
    invoice = Invoice.objects.filter(scope_filter(actor, READ, Invoice), id=invoice_id).first()
    if invoice is None:
        raise Problem("not_found")
    return _pdf(invoice, lang)


# the client's link ------------------------------------------------------------------------------------------------


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@transaction.atomic
def send(actor: Actor, invoice_id: uuid.UUID, *, email: str, lang: Language, lock: int | None) -> InvoiceView:
    """E-mail the client a link to the PDF. A new link replaces the earlier one."""
    invoice = _locked(actor, ISSUE, invoice_id, lock)
    if invoice.status != "issued":
        raise Problem("state.invalid_transition", "Issue the invoice before sending it.")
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
    send_templated([address], "billing_invoice", {"link": link, "number": invoice.number, "seller": seller,
                                                  "due": day(invoice.due_date, lang)}, lang)  # fmt: skip
    audit.record("billing.invoice.sent", "invoice", invoice.id, {"to": address}, actor_id=actor.identity_id)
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
