"""Commercial API schemas. Money is in minor units; quantities are decimal strings (three places)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from ninja import Field, Schema

Unit = Literal["hour", "day", "deliverable", "month", "item"]
Kind = Literal["fixed", "tm", "retainer"]


# catalogue ---------------------------------------------------------------------------------------------------------


class JobRoleOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    archived: bool


class JobRoleIn(Schema):
    name_en: str = Field("", max_length=200)
    name_ar: str = Field("", max_length=200)
    archived: bool | None = None


class EffortSchema(Schema):
    job_role_id: uuid.UUID
    minutes_per_unit: int = Field(gt=0, le=1_000_000)


class ServiceOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    description_en: str
    description_ar: str
    category: str
    unit: str
    default_deliverables: list[str]
    effort: list[EffortSchema]
    archived: bool


class ServiceIn(Schema):
    name_en: str = Field("", max_length=200)
    name_ar: str = Field("", max_length=200)
    description_en: str = Field("", max_length=5000)
    description_ar: str = Field("", max_length=5000)
    category: str = Field("", max_length=100)
    unit: Unit
    default_deliverables: list[str] = Field(default_factory=list, max_length=30)
    effort: list[EffortSchema] = Field(default_factory=list, max_length=30)
    archived: bool | None = None


class RateLineSchema(Schema):
    service_id: uuid.UUID | None = None
    job_role_id: uuid.UUID | None = None
    price_minor: int = Field(ge=0)


class RateCardOut(Schema):
    id: uuid.UUID
    name: str
    currency: str
    company_id: uuid.UUID | None
    valid_from: date
    valid_to: date | None
    archived: bool
    lines: list[RateLineSchema]


class RateCardIn(Schema):
    name: str = Field("", max_length=120)
    currency: str = Field(min_length=3, max_length=3)
    company_id: uuid.UUID | None = None
    valid_from: date
    valid_to: date | None = None
    archived: bool = False
    lines: list[RateLineSchema] = Field(default_factory=list, max_length=500)


class CostRateOut(Schema):
    id: uuid.UUID
    job_role_id: uuid.UUID
    currency: str
    cost_minor: int
    valid_from: date


class CostRateIn(Schema):
    job_role_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    cost_minor: int = Field(ge=0)
    valid_from: date


class CommercialSettingsOut(Schema):
    discount_threshold_bp: int


class CommercialSettingsIn(Schema):
    discount_threshold_bp: int = Field(ge=0, le=10_000)


# proposals ---------------------------------------------------------------------------------------------------------


class LineIn(Schema):
    service_id: uuid.UUID | None = None
    description_en: str = Field("", max_length=500)
    description_ar: str = Field("", max_length=500)
    unit: Unit | None = None
    quantity: Decimal = Field(Decimal(1), max_digits=12, decimal_places=3)
    unit_price_minor: int | None = None  # empty: the rate-card price
    discount_bp: int = Field(0, ge=0, le=10_000)
    tax_code_id: uuid.UUID | None = None


class LinesIn(Schema):
    lines: list[LineIn] = Field(max_length=200)


class LineOut(Schema):
    id: uuid.UUID
    position: int
    service_id: uuid.UUID | None
    description_en: str
    description_ar: str
    unit: str
    quantity: Decimal
    unit_price_minor: int
    list_price_minor: int | None
    custom_price: bool
    discount_bp: int
    tax_code_id: uuid.UUID | None
    tax_bp: int
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int


class ProposalOut(Schema):
    id: uuid.UUID
    number: str
    version: int
    parent_id: uuid.UUID | None
    opportunity_id: uuid.UUID
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    contact_id: uuid.UUID | None
    legal_entity_id: uuid.UUID
    currency: str
    language: str
    title: str
    status: str
    issue_date: date
    valid_until: date
    terms_en: str
    terms_ar: str
    payment_terms_days: int
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    taxes: dict[str, int]
    effective_discount_bp: int
    threshold_bp: int
    needs_approval: bool
    review_comment: str
    decided_by_name: str
    decision_comment: str
    owner_name: str
    lines: list[LineOut]
    margin_bp: int | None
    lock: int
    can_edit: bool
    can_approve: bool


class ProposalIn(Schema):
    opportunity_id: uuid.UUID
    title: str = Field("", max_length=200)
    legal_entity_id: uuid.UUID | None = None
    language: Literal["en", "ar"] = "en"
    valid_days: int = Field(30, ge=1, le=365)


class ProposalPatch(Schema):
    title: str | None = Field(None, max_length=200)
    terms_en: str | None = Field(None, max_length=20_000)
    terms_ar: str | None = Field(None, max_length=20_000)
    language: Literal["en", "ar"] | None = None
    valid_until: date | None = None
    payment_terms_days: int | None = Field(None, ge=0, le=365)
    contact_id: uuid.UUID | None = None


class PreviewLineOut(Schema):
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    unit_price_minor: int


class PreviewOut(Schema):
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    taxes: dict[str, int]
    effective_discount_bp: int
    needs_approval: bool
    lines: list[PreviewLineOut]


class ReviewIn(Schema):
    decision: Literal["approve", "return"]
    comment: str = Field("", max_length=5000)


class SendIn(Schema):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# agreements --------------------------------------------------------------------------------------------------------


class AgreementLineOut(Schema):
    service_id: uuid.UUID | None
    description_en: str
    description_ar: str
    unit: str
    quantity: Decimal
    unit_price_minor: int
    discount_bp: int
    tax_code_id: uuid.UUID | None
    tax_bp: int
    total_minor: int
    allowance: bool


class BillingSchema(Schema):
    due_date: date
    description: str = Field("", max_length=300)
    amount_minor: int = Field(ge=0)


class VersionOut(Schema):
    number: int
    status: str
    start_date: date
    end_date: date | None
    auto_renew: bool
    renewal_notice_days: int
    payment_terms_days: int
    terms_en: str
    terms_ar: str
    gross_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    retainer_fee_minor: int | None
    rollover_rule: str
    rollover_cap: Decimal | None
    overage_rate_minor: int | None
    change_order_id: uuid.UUID | None
    approved_by_name: str
    lines: list[AgreementLineOut]
    billing: list[BillingSchema]


class AgreementOut(Schema):
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    legal_entity_id: uuid.UUID
    opportunity_id: uuid.UUID | None
    proposal_id: uuid.UUID | None
    kind: str
    currency: str
    status: str
    current_version: int
    owner_name: str
    versions: list[VersionOut]
    lock: int
    can_edit: bool
    can_approve: bool
    can_activate: bool
    can_change: bool


class AgreementRowOut(Schema):
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    kind: str
    currency: str
    status: str
    current_version: int
    start_date: date
    end_date: date | None
    total_minor: int
    owner_name: str


class AgreementIn(Schema):
    """From an accepted proposal (L-8) or a won opportunity (L-9); exactly one of the two."""

    proposal_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    kind: Kind
    legal_entity_id: uuid.UUID | None = None
    confirm_won: bool = False


class AgreementLineIn(LineIn):
    allowance: bool | None = None


class AgreementPatch(Schema):
    name: str | None = Field(None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    auto_renew: bool | None = None
    renewal_notice_days: int | None = Field(None, ge=0, le=365)
    payment_terms_days: int | None = Field(None, ge=0, le=365)
    terms_en: str | None = Field(None, max_length=20_000)
    terms_ar: str | None = Field(None, max_length=20_000)
    retainer_fee_minor: int | None = Field(None, ge=0)
    rollover_rule: Literal["none", "full", "cap"] | None = None
    rollover_cap: Decimal | None = Field(None, ge=0, max_digits=12, decimal_places=3)
    overage_rate_minor: int | None = Field(None, ge=0)
    lines: list[AgreementLineIn] | None = Field(None, max_length=200)
    billing: list[BillingSchema] | None = Field(None, max_length=120)


class AgreementReviewIn(Schema):
    decision: Literal["approve", "return"]
    comment: str = Field("", max_length=5000)


# change orders -----------------------------------------------------------------------------------------------------


class ChangeLineOut(Schema):
    service_id: uuid.UUID | None
    description_en: str
    description_ar: str
    unit: str
    quantity_delta: Decimal
    unit_price_minor: int
    amount_minor: int
    allowance: bool


class ChangeOrderOut(Schema):
    id: uuid.UUID
    agreement_id: uuid.UUID
    number: str
    base_version: int
    title: str
    reason: str
    status: str
    delta_total_minor: int
    billing_date: date | None
    review_comment: str
    decided_by_name: str
    applied_version: int | None
    lock: int
    lines: list[ChangeLineOut]
    can_edit: bool
    can_approve: bool


class ChangeOrderIn(Schema):
    title: str = Field(min_length=1, max_length=200)
    reason: str = Field("", max_length=5000)


class ChangeLineIn(Schema):
    service_id: uuid.UUID | None = None
    description_en: str = Field("", max_length=500)
    description_ar: str = Field("", max_length=500)
    unit: Unit | None = None
    quantity_delta: Decimal = Field(max_digits=12, decimal_places=3)
    unit_price_minor: int | None = Field(None, ge=0)
    tax_code_id: uuid.UUID | None = None
    allowance: bool | None = None


class ChangeLinesIn(Schema):
    lines: list[ChangeLineIn] = Field(max_length=200)
    billing_date: date | None = None


class ChangeReviewIn(Schema):
    decision: Literal["approve", "reject"]
    comment: str = Field("", max_length=5000)


class ChangeSendIn(SendIn):
    language: Literal["en", "ar"] = "en"


# public decision link ----------------------------------------------------------------------------------------------


class DecisionLineOut(Schema):
    description: str
    quantity: str
    total_minor: int


class DecisionOut(Schema):
    kind: str
    number: str
    title: str
    organization_name: str
    client_name: str
    language: str
    currency: str
    total_minor: int
    valid_until: date | None
    lines: list[DecisionLineOut]


class DecisionIn(Schema):
    accept: bool
    name: str = Field(min_length=1, max_length=200)
    comment: str = Field("", max_length=5000)
