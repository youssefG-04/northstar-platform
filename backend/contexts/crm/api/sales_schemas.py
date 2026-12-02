"""Schemas for sales settings, leads, opportunities, activities, targets and performance (S1.3)."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from ninja import Field, Schema

from .schemas import MemberOut, NameOut

Outcome = Literal["open", "won", "lost"]
LeadStatus = Literal["new", "contacted", "qualified", "disqualified", "converted"]
Priority = Literal["", "low", "medium", "high"]
CustomEntity = Literal["companies", "contacts", "leads", "opportunities"]


# settings --------------------------------------------------------------------------------------------------------


class StageOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    position: int
    probability: int
    outcome: Outcome
    archived: bool


class PipelineOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    is_default: bool
    archived: bool
    stages: list[StageOut]


class StageIn(Schema):
    id: uuid.UUID | None = None
    name_en: str = ""
    name_ar: str = ""
    probability: int = 0
    outcome: str = "open"


class PipelineIn(Schema):
    name_en: str = ""
    name_ar: str = ""
    is_default: bool = False
    stages: list[StageIn] = Field(min_length=1, max_length=30)


class SourceOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    archived: bool


class SourceIn(Schema):
    name_en: str = ""
    name_ar: str = ""
    archived: bool = False


class FieldOptionSchema(Schema):
    value: str
    en: str = ""
    ar: str = ""


class CustomFieldOut(Schema):
    id: uuid.UUID
    entity: CustomEntity
    key: str
    kind: Literal["text", "number", "date", "select", "checkbox"]
    label_en: str
    label_ar: str
    options: list[FieldOptionSchema]
    required: bool
    position: int
    archived: bool


class CustomFieldIn(Schema):
    entity: str = ""
    key: str = ""
    kind: str = ""
    label_en: str = ""
    label_ar: str = ""
    options: list[FieldOptionSchema] = Field(default_factory=list, max_length=50)
    required: bool = False
    position: int = 0
    archived: bool | None = None


# leads -----------------------------------------------------------------------------------------------------------


class SourceRefOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str


class LeadOut(Schema):
    id: uuid.UUID
    name: str
    company_name: str
    contact_name: str
    email: str
    phone: str
    industry: str
    source: SourceRefOut | None
    status: LeadStatus
    priority: Priority
    value_minor: int
    currency: str
    interested_services: list[str]
    next_followup: date | None
    notes: str
    custom: dict[str, Any]
    owner: MemberOut | None
    converted_opportunity_id: uuid.UUID | None
    converted_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


class LeadPage(Schema):
    items: list[LeadOut]
    next_cursor: str | None


class LeadIn(Schema):
    name: str
    company_name: str = ""
    contact_name: str = ""
    email: str = ""
    phone: str = ""
    industry: str = ""
    priority: str = ""
    value_minor: int = 0
    currency: str
    interested_services: list[str] = Field(default_factory=list)
    next_followup: date | None = None
    notes: str = ""
    source_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    custom: dict[str, Any] = Field(default_factory=dict)


class LeadPatch(Schema):
    name: str | None = None
    company_name: str | None = None
    contact_name: str | None = None
    email: str | None = None
    phone: str | None = None
    industry: str | None = None
    priority: str | None = None
    value_minor: int | None = None
    currency: str | None = None
    interested_services: list[str] | None = None
    next_followup: date | None = None
    notes: str | None = None
    status: str | None = None
    source_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None
    custom: dict[str, Any] | None = None


class ConversionPlanOut(Schema):
    company_id: uuid.UUID | None
    company_name: str
    contact_id: uuid.UUID | None
    creates_company: bool
    creates_contact: bool


class ConvertIn(Schema):
    confirmed: bool = False
    expected_close: date | None = None
    pipeline_id: uuid.UUID | None = None


class ConvertOut(Schema):
    opportunity_id: uuid.UUID


# opportunities -----------------------------------------------------------------------------------------------------


class RefOut(Schema):
    id: uuid.UUID
    name: NameOut


class StageRefOut(Schema):
    id: uuid.UUID
    name: NameOut
    outcome: Outcome
    probability: int


class OpportunityOut(Schema):
    id: uuid.UUID
    name: str
    company: RefOut
    contact_id: uuid.UUID | None
    pipeline_id: uuid.UUID
    stage: StageRefOut
    probability: int
    value_minor: int
    currency: str
    expected_close: date | None
    actual_close: date | None
    lost_reason: str
    services: list[str]
    competitors: str
    notes: str
    custom: dict[str, Any]
    owner: MemberOut | None
    lead_id: uuid.UUID | None
    frozen: bool
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


class OpportunityPage(Schema):
    items: list[OpportunityOut]
    next_cursor: str | None


class OpportunityIn(Schema):
    name: str
    company_id: uuid.UUID
    contact_id: uuid.UUID | None = None
    pipeline_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    value_minor: int = 0
    currency: str
    expected_close: date | None = None
    services: list[str] = Field(default_factory=list)
    competitors: str = ""
    notes: str = ""
    owner_id: uuid.UUID | None = None
    custom: dict[str, Any] = Field(default_factory=dict)


class OpportunityPatch(Schema):
    name: str | None = None
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    value_minor: int | None = None
    currency: str | None = None
    expected_close: date | None = None
    services: list[str] | None = None
    competitors: str | None = None
    notes: str | None = None
    owner_id: uuid.UUID | None = None
    custom: dict[str, Any] | None = None


class MoveStageIn(Schema):
    stage_id: uuid.UUID
    confirmed: bool = False
    lost_reason: str = Field(default="", max_length=2000)


class BoardColumnOut(Schema):
    stage: StageRefOut
    count: int
    total_minor: dict[str, int]
    cards: list[OpportunityOut]


class BoardOut(Schema):
    pipeline_id: uuid.UUID
    columns: list[BoardColumnOut]


# activities ------------------------------------------------------------------------------------------------------


class ActivityOut(Schema):
    id: uuid.UUID
    kind: Literal["call", "meeting", "email", "task"]
    subject: str
    due_at: datetime | None
    status: Literal["open", "done", "cancelled"]
    done_at: datetime | None
    outcome: str
    notes: str
    company_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    owner: MemberOut | None
    version: int
    created_at: datetime
    can_edit: bool


class ActivityPage(Schema):
    items: list[ActivityOut]
    next_cursor: str | None


class ActivityIn(Schema):
    kind: str
    subject: str
    due_at: datetime | None = None
    notes: str = ""
    company_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    owner_id: uuid.UUID | None = None


class ActivityPatch(Schema):
    kind: str | None = None
    subject: str | None = None
    due_at: datetime | None = None
    notes: str | None = None
    owner_id: uuid.UUID | None = None


class FinishIn(Schema):
    status: Literal["done", "cancelled"] = "done"
    outcome: str = Field(default="", max_length=5000)


# targets and performance -----------------------------------------------------------------------------------------


class TargetIn(Schema):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    unit_id: uuid.UUID | None = None
    member_id: uuid.UUID | None = None
    amount_minor: int | None = None
    currency: str


class SubjectOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str


class PerformanceLineOut(Schema):
    subject: SubjectOut | None
    won_count: int
    lost_count: int
    won_minor: dict[str, int]
    pipeline_weighted_minor: dict[str, int]
    target_minor: dict[str, int]


class MergeIn(Schema):
    survivor_id: uuid.UUID
