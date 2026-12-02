"""Validation of company and contact fields, shared by the API, CSV imports and future AI tools.

The same rules run for every client of the module (BACKEND_ARCHITECTURE §3: "there is no second path to data").
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from .normalize import (
    company_name_key,
    normalize_email,
    normalize_phone,
    normalize_tax_id,
    normalize_website,
    search_key,
)

LIFECYCLES = ("prospect", "client", "former")
CHANNELS = ("email", "phone", "whatsapp")

COMPANY_FIELDS = ("name_en", "name_ar", "lifecycle", "industry", "website", "email", "phone", "tax_id", "notes")
CONTACT_FIELDS = ("name", "job_title", "email", "phone", "preferred_channel", "notes")

MAX_LENGTH = {
    "name_en": 200,
    "name_ar": 200,
    "name": 200,
    "industry": 100,
    "job_title": 120,
    "website": 255,
    "email": 254,
    "phone": 40,
    "tax_id": 40,
    "notes": 5000,
}


@dataclass(frozen=True)
class FieldError:
    field: str
    code: str  # required | name_required | too_long | invalid_email | invalid_phone | invalid_url | invalid_choice
    #            | channel_missing | invalid


@dataclass(frozen=True)
class CompanyData:
    name_en: str
    name_ar: str
    lifecycle: str
    industry: str
    website: str
    email: str
    phone: str
    tax_id: str
    notes: str
    domain: str
    name_en_key: str
    name_ar_key: str
    search_text: str

    def duplicate_keys(self) -> dict[str, tuple[str, str]]:
        """Input field -> (stored key column, value) for each non-empty duplicate key."""
        keys = {
            "name_en": ("name_en_key", self.name_en_key),
            "name_ar": ("name_ar_key", self.name_ar_key),
            "website": ("domain", self.domain),
            "tax_id": ("tax_id", self.tax_id),
        }
        return {f: kv for f, kv in keys.items() if kv[1]}


@dataclass(frozen=True)
class ContactData:
    name: str
    job_title: str
    email: str
    phone: str
    phone_key: str
    preferred_channel: str
    notes: str
    search_text: str

    def duplicate_keys(self) -> dict[str, tuple[str, str]]:
        keys = {"email": ("email", self.email), "phone": ("phone_key", self.phone_key)}
        return {f: kv for f, kv in keys.items() if kv[1]}


@dataclass
class _Reader:
    raw: Mapping[str, object]
    errors: list[FieldError] = field(default_factory=list)

    def text(self, name: str) -> str:
        value = self.raw.get(name)
        if value is None:
            return ""
        if not isinstance(value, str):
            self.errors.append(FieldError(name, "invalid"))
            return ""
        value = " ".join(value.split()) if name != "notes" else value.strip()
        if len(value) > MAX_LENGTH.get(name, 200):
            self.errors.append(FieldError(name, "too_long"))
        return value

    def normalized(self, name: str, value: str, normalize: Callable[[str], str]) -> str:
        if not value:
            return ""
        try:
            return normalize(value)
        except ValueError as exc:
            self.errors.append(FieldError(name, str(exc)))
            return ""


def _search_text(*parts: str) -> str:
    return " ".join(p for p in (search_key(x) for x in parts) if p)


def clean_company(raw: Mapping[str, object]) -> tuple[CompanyData | None, list[FieldError]]:
    r = _Reader(raw)
    name_en, name_ar = r.text("name_en"), r.text("name_ar")
    if not name_en and not name_ar:
        r.errors.append(FieldError("name_en", "name_required"))
    lifecycle = r.text("lifecycle") or "prospect"
    if lifecycle not in LIFECYCLES:
        r.errors.append(FieldError("lifecycle", "invalid_choice"))
    industry, notes = r.text("industry"), r.text("notes")
    email = r.normalized("email", r.text("email"), normalize_email)
    phone_text = r.text("phone")
    phone_key = r.normalized("phone", phone_text, normalize_phone)
    website_text = r.text("website")
    website, domain = "", ""
    if website_text:
        try:
            website, domain = normalize_website(website_text)
        except ValueError as exc:
            r.errors.append(FieldError("website", str(exc)))
    tax_text = r.text("tax_id")
    tax_id = normalize_tax_id(tax_text) if tax_text else ""
    if tax_text and not tax_id:
        r.errors.append(FieldError("tax_id", "invalid"))
    if r.errors:
        return None, r.errors
    return CompanyData(
        name_en=name_en,
        name_ar=name_ar,
        lifecycle=lifecycle,
        industry=industry,
        website=website,
        email=email,
        phone=phone_text,
        tax_id=tax_id,
        notes=notes,
        domain=domain,
        name_en_key=company_name_key(name_en) if name_en else "",
        name_ar_key=company_name_key(name_ar) if name_ar else "",
        search_text=_search_text(name_en, name_ar, email, domain, tax_id, phone_key, industry),
    ), []


def clean_contact(raw: Mapping[str, object]) -> tuple[ContactData | None, list[FieldError]]:
    r = _Reader(raw)
    name = r.text("name")
    if not name:
        r.errors.append(FieldError("name", "required"))
    job_title, notes = r.text("job_title"), r.text("notes")
    email = r.normalized("email", r.text("email"), normalize_email)
    phone_text = r.text("phone")
    phone_key = r.normalized("phone", phone_text, normalize_phone)
    channel = r.text("preferred_channel")
    if channel and channel not in CHANNELS:
        r.errors.append(FieldError("preferred_channel", "invalid_choice"))
    elif channel == "email" and not email:
        r.errors.append(FieldError("email", "channel_missing"))
    elif channel in {"phone", "whatsapp"} and not phone_key:
        r.errors.append(FieldError("phone", "channel_missing"))
    if r.errors:
        return None, r.errors
    return ContactData(
        name=name,
        job_title=job_title,
        email=email,
        phone=phone_text,
        phone_key=phone_key,
        preferred_channel=channel,
        notes=notes,
        search_text=_search_text(name, email, phone_key, job_title),
    ), []
