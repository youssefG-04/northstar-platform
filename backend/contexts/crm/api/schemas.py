"""Request and response schemas for companies and contacts (API_SPECIFICATION §3)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from ninja import Field, Schema

Lifecycle = Literal["prospect", "client", "former"]
Channel = Literal["", "email", "phone", "whatsapp"]


class NameIn(Schema):
    en: str = ""
    ar: str = ""


class NamePatch(Schema):
    en: str | None = None
    ar: str | None = None


class NameOut(Schema):
    en: str
    ar: str


class MemberOut(Schema):
    id: uuid.UUID
    name: str
    email: str


class UnitRefOut(Schema):
    id: uuid.UUID
    name: NameOut


class CompanyOut(Schema):
    id: uuid.UUID
    name: NameOut
    lifecycle: Lifecycle
    industry: str
    website: str
    domain: str
    email: str
    phone: str
    tax_id: str
    notes: str
    owner: MemberOut | None
    account_manager: MemberOut | None
    team: UnitRefOut | None
    custom: dict[str, Any]
    archived: bool
    merged_into_id: uuid.UUID | None
    contacts_count: int
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


class CompanyPage(Schema):
    items: list[CompanyOut]
    next_cursor: str | None


# Text fields are plain strings: the domain layer validates them, so the API and CSV imports report the same codes.
class CompanyIn(Schema):
    name: NameIn
    lifecycle: str = "prospect"
    industry: str = ""
    website: str = ""
    email: str = ""
    phone: str = ""
    tax_id: str = ""
    notes: str = ""
    owner_id: uuid.UUID | None = None
    account_manager_id: uuid.UUID | None = None
    custom: dict[str, Any] = Field(default_factory=dict)


class CompanyPatch(Schema):
    name: NamePatch | None = None
    lifecycle: str | None = None
    industry: str | None = None
    website: str | None = None
    email: str | None = None
    phone: str | None = None
    tax_id: str | None = None
    notes: str | None = None
    owner_id: uuid.UUID | None = None
    account_manager_id: uuid.UUID | None = None
    custom: dict[str, Any] | None = None


class CompanyRefOut(Schema):
    id: uuid.UUID
    name: NameOut


class ContactOut(Schema):
    id: uuid.UUID
    company: CompanyRefOut
    name: str
    job_title: str
    email: str
    phone: str
    preferred_channel: Channel
    notes: str
    custom: dict[str, Any]
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


class ContactPage(Schema):
    items: list[ContactOut]
    next_cursor: str | None


class ContactIn(Schema):
    company_id: uuid.UUID
    name: str
    job_title: str = ""
    email: str = ""
    phone: str = ""
    preferred_channel: str = ""
    notes: str = ""
    custom: dict[str, Any] = Field(default_factory=dict)


class ContactPatch(Schema):
    company_id: uuid.UUID | None = None
    name: str | None = None
    job_title: str | None = None
    email: str | None = None
    phone: str | None = None
    preferred_channel: str | None = None
    notes: str | None = None
    custom: dict[str, Any] | None = None


class ImportIn(Schema):
    csv: str = Field(max_length=3_000_000)  # the domain enforces 2 MB of UTF-8; this bounds the request first
    mode: Literal["validate", "commit"] = "validate"


class RowError(Schema):
    row: int
    field: str
    code: str


class ImportOut(Schema):
    entity: Literal["companies", "contacts", "leads"]
    rows: int
    created: int
    committed: bool
    ignored_columns: list[str]
    errors: list[RowError]


class ReassignIn(Schema):
    company_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    owner_id: uuid.UUID


class ReassignOut(Schema):
    reassigned: int


class UnitCountsOut(Schema):
    team: UnitRefOut | None
    prospect: int
    client: int
    former: int
    total: int
