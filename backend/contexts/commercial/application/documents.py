"""Bilingual PDF documents (FR-COM-03; R-6) rendered by the kernel PDF engine (WeasyPrint)."""

import uuid
from decimal import Decimal
from typing import Any

from django.template.loader import render_to_string

from contexts.finance.application.fx import minor_digits
from contexts.iam.policy import Actor
from kernel.pdf import render

from ..domain.pricing import half_up
from ..infrastructure.models import ChangeOrder, Proposal
from .agreements import get_change_order
from .proposals import get_proposal

ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
LABELS = {
    "en": {"proposal": "Proposal", "change_order": "Change order", "version": "version", "client": "Client",
           "date": "Date", "valid": "Valid until", "service": "Service", "qty": "Quantity", "price": "Unit price",
           "discount": "Discount", "tax": "Tax", "total": "Total", "subtotal": "Subtotal", "tax_line": "VAT",
           "grand": "Total due", "page": "Page", "tax_registration": "Tax registration",
           "payment": "Payment due within {days} days of invoice."},
    "ar": {"proposal": "عرض سعر", "change_order": "أمر تغيير", "version": "الإصدار", "client": "العميل",
           "date": "التاريخ", "valid": "صالح حتى", "service": "الخدمة", "qty": "الكمية", "price": "سعر الوحدة",
           "discount": "الخصم", "tax": "الضريبة", "total": "الإجمالي", "subtotal": "المجموع الفرعي",
           "tax_line": "ضريبة القيمة المضافة", "grand": "الإجمالي المستحق", "page": "صفحة",
           "tax_registration": "رقم التسجيل الضريبي", "payment": "يُسدَّد خلال {days} يومًا من تاريخ الفاتورة."},
}  # fmt: skip
UNIT_LABELS = {
    "en": {"hour": "h", "day": "days", "deliverable": "deliverables", "month": "months", "item": ""},
    "ar": {"hour": "ساعة", "day": "يوم", "deliverable": "مخرج", "month": "شهر", "item": ""},
}


def _pick(lang: str, en: str, ar: str) -> str:
    """The text in the document language, falling back to the other one."""
    return (ar or en) if lang == "ar" else (en or ar)


def money(minor: int, currency: str, lang: str) -> str:
    digits = minor_digits(currency)
    text = f"{Decimal(minor).scaleb(-digits):,.{digits}f}"
    if lang == "ar":
        text = text.replace(",", "٬").replace(".", "٫").translate(ARABIC_DIGITS)
    return f"{text} {currency}"


def number(value: Decimal | int, lang: str) -> str:
    text = f"{Decimal(value).normalize():f}"
    return text.replace(".", "٫").translate(ARABIC_DIGITS) if lang == "ar" else text


def percent(bp: int, lang: str) -> str:
    text = f"{Decimal(bp) / 100:f}".rstrip("0").rstrip(".") + "%"
    return text.replace(".", "٫").translate(ARABIC_DIGITS) if lang == "ar" else text


def day(value: Any, lang: str) -> str:
    text = value.isoformat() if value else ""
    return text.translate(ARABIC_DIGITS) if lang == "ar" else text


def _entity(entity: Any, lang: str) -> tuple[str, str, str]:
    name = (entity.name_ar or entity.name_en) if lang == "ar" else (entity.name_en or entity.name_ar)
    return name, entity.address, entity.tax_registration


def _render(kind: str, lang: str, context: dict[str, Any]) -> bytes:
    return render_document(LABELS[lang][kind], lang, context)


def render_document(heading: str, lang: str, context: dict[str, Any]) -> bytes:
    """The organization's document layout, also used for invoices."""
    t = LABELS[lang]
    html = render_to_string("commercial/document.html", {
        "lang": lang, "dir": "rtl" if lang == "ar" else "ltr", "heading": heading, "version_label": t["version"],
        "client_label": t["client"], "date_label": t["date"], "valid_label": t["valid"], "col_service": t["service"],
        "col_qty": t["qty"], "col_price": t["price"], "col_discount": t["discount"], "col_tax": t["tax"],
        "col_total": t["total"], "subtotal_label": t["subtotal"], "discount_label": t["discount"],
        "tax_line_label": t["tax_line"], "total_label": t["grand"], "page_label": t["page"],
        "tax_label": t["tax_registration"], "discounted": any(li["discount"] for li in context["lines"]), **context,
    })  # fmt: skip
    return render(html)


def proposal_pdf(p: Proposal) -> bytes:
    lang = p.language
    name, address, registration = _entity(p.legal_entity, lang)
    lines = list(p.lines.order_by("position", "id"))
    taxes: dict[int, int] = {}
    for li in lines:
        if li.tax_minor:
            taxes[li.tax_bp] = taxes.get(li.tax_bp, 0) + li.tax_minor
    return _render("proposal", lang, {
        "number": f"{p.number}", "version": number(p.version, lang), "entity_name": name, "entity_address": address,
        "tax_registration": registration,
        "client": _pick(lang, p.company.name_en, p.company.name_ar),
        "issue_date": day(p.issue_date, lang), "valid_until": day(p.valid_until, lang), "title": p.title,
        "lines": [{
            "description": _pick(lang, li.description_en, li.description_ar),
            "quantity": number(li.quantity, lang), "unit": UNIT_LABELS[lang].get(li.unit, ""),
            "price": money(li.unit_price_minor, p.currency, lang),
            "discount": percent(li.discount_bp, lang) if li.discount_bp else "",
            "tax": percent(li.tax_bp, lang) if li.tax_bp else "", "total": money(li.total_minor, p.currency, lang),
        } for li in lines],
        "subtotal": money(p.gross_minor, p.currency, lang),
        "discount": money(p.discount_minor, p.currency, lang) if p.discount_minor else "",
        "taxes": [{"rate": percent(r, lang), "amount": money(a, p.currency, lang)} for r, a in sorted(taxes.items())],
        "total": money(p.total_minor, p.currency, lang),
        "payment_terms": LABELS[lang]["payment"].format(days=number(p.payment_terms_days, lang)),
        "terms": p.terms_ar if lang == "ar" else p.terms_en,
    })  # fmt: skip


def change_order_pdf(co: ChangeOrder, lang: str) -> bytes:
    agreement = co.agreement
    name, address, registration = _entity(agreement.legal_entity, lang)
    lines = list(co.lines.all())
    rows, total_minor = [], 0
    for li in lines:
        amount = half_up(li.quantity_delta * li.unit_price_minor)  # the same rounding as the stored total
        total_minor += amount
        rows.append({
            "description": _pick(lang, li.description_en, li.description_ar),
            "quantity": number(li.quantity_delta, lang), "unit": UNIT_LABELS[lang].get(li.unit, ""),
            "price": money(li.unit_price_minor, agreement.currency, lang), "discount": "", "tax": "",
            "total": money(amount, agreement.currency, lang),
        })  # fmt: skip
    company = agreement.company
    return _render("change_order", lang, {
        "number": co.number, "version": number(co.base_version + 1, lang), "entity_name": name,
        "entity_address": address, "tax_registration": registration,
        "client": (company.name_ar or company.name_en) if lang == "ar" else (company.name_en or company.name_ar),
        "issue_date": day(co.created_at.date(), lang), "valid_until": None, "title": co.title, "lines": rows,
        "subtotal": money(co.delta_total_minor, agreement.currency, lang), "discount": "", "taxes": [],
        "total": money(co.delta_total_minor, agreement.currency, lang), "payment_terms": "", "terms": co.reason,
    })  # fmt: skip


def proposal_file(actor: Actor, proposal_id: uuid.UUID) -> tuple[str, bytes]:
    """The PDF a reader of the proposal may download (R-6: the text layer keeps Arabic in logical order)."""
    view = get_proposal(actor, proposal_id)  # the scope check comes first
    p = Proposal.objects.select_related("company", "legal_entity").get(id=view.id)
    return f"{p.number}-v{p.version}", proposal_pdf(p)


def change_order_file(actor: Actor, change_order_id: uuid.UUID, lang: str) -> tuple[str, bytes]:
    view = get_change_order(actor, change_order_id)
    co = ChangeOrder.objects.select_related("agreement__company", "agreement__legal_entity").get(id=view.id)
    return co.number, change_order_pdf(co, lang)
