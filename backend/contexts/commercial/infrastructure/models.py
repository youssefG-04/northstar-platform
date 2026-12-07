"""Catalogue, rate cards, cost rates, proposals, agreements, change orders, acceptance (S1.4; DATABASE_ARCHITECTURE
§3 commercial). Money in minor units (BIGINT); quantities exact (NUMERIC 12,3)."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.states import (
    AGREEMENT_STATUSES,
    AGREEMENT_TYPES,
    CHANGE_ORDER_STATUSES,
    PROPOSAL_STATUSES,
    ROLLOVER_RULES,
    UNITS,
    VERSION_STATUSES,
)


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


def _has_name() -> models.CheckConstraint:
    return models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="%(app_label)s_%(class)s_named")


def Quantity() -> "models.DecimalField[Any, Any]":
    return models.DecimalField(max_digits=12, decimal_places=3)


class CommercialSettings(TenantModel):
    """One row per organization: the discount above which another person must approve (L-7)."""

    discount_threshold_bp = models.PositiveIntegerField(default=300)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="commercial_settings_one"),
        ]


# catalogue -----------------------------------------------------------------------------------------------------


class JobRole(TenantModel):
    """A delivery role used for effort, sell rates and cost rates (designer, copywriter...). People's positions
    (S1.1) map to these."""

    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [*TenantModel.Meta.constraints, _has_name()]


class Service(TenantModel):
    name_en = models.CharField(max_length=200, blank=True, default="")
    name_ar = models.CharField(max_length=200, blank=True, default="")
    description_en = models.TextField(blank=True, default="")
    description_ar = models.TextField(blank=True, default="")
    category = models.CharField(max_length=100, blank=True, default="")
    unit = models.CharField(max_length=12, choices=_choices(UNITS))
    default_deliverables = models.JSONField(default=list, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            _has_name(),
            models.CheckConstraint(condition=models.Q(unit__in=UNITS), name="commercial_service_unit_valid"),
        ]


class ServiceEffort(TenantModel):
    """Effort template: minutes of a job role per unit of the service (drives tentative demand)."""

    service = TenantForeignKey(Service, on_delete=models.CASCADE, related_name="effort")
    job_role = TenantForeignKey(JobRole, related_name="+")
    minutes_per_unit = models.PositiveIntegerField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "service", "job_role"], name="commercial_effort_uniq"),
        ]


class RateCard(TenantModel):
    """Sell prices in one currency, for the organization or one client (override), valid over a date range."""

    name = models.CharField(max_length=120)
    currency = models.CharField(max_length=3)
    company = TenantForeignKey("crm.Company", null=True, blank=True, related_name="+")
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=models.F("valid_from")),
                name="commercial_ratecard_dates",
            ),
        ]


class RateCardLine(TenantModel):
    rate_card = TenantForeignKey(RateCard, on_delete=models.CASCADE, related_name="lines")
    service = TenantForeignKey(Service, null=True, blank=True, related_name="+")
    job_role = TenantForeignKey(JobRole, null=True, blank=True, related_name="+")
    price_minor = models.BigIntegerField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=(models.Q(service__isnull=False) & models.Q(job_role__isnull=True))
                | (models.Q(service__isnull=True) & models.Q(job_role__isnull=False)),
                name="commercial_rateline_one_subject",
            ),
            models.CheckConstraint(condition=models.Q(price_minor__gte=0), name="commercial_rateline_price"),
        ]


class CostRate(TenantModel):
    """Standard hourly cost of a job role (class `COST`; never individual pay, so `COST` never reveals `COMP`)."""

    job_role = TenantForeignKey(JobRole, related_name="+")
    currency = models.CharField(max_length=3)
    cost_minor = models.BigIntegerField()
    valid_from = models.DateField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "job_role", "currency", "valid_from"], name="commercial_costrate_uniq"
            ),
            models.CheckConstraint(condition=models.Q(cost_minor__gte=0), name="commercial_costrate_positive"),
        ]


# proposals -------------------------------------------------------------------------------------------------------


class Proposal(TenantModel):
    number = models.CharField(max_length=40)
    version = models.PositiveIntegerField(default=1)
    parent = TenantForeignKey("self", null=True, blank=True, related_name="+")
    opportunity = TenantForeignKey("crm.Opportunity", related_name="+")
    company = TenantForeignKey("crm.Company", related_name="+")
    contact = TenantForeignKey("crm.Contact", null=True, blank=True, related_name="+")
    legal_entity = TenantForeignKey("finance.LegalEntity", related_name="+")
    currency = models.CharField(max_length=3)
    language = models.CharField(max_length=2, default="en")  # the client's document language
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=12, choices=_choices(PROPOSAL_STATUSES), default="draft")
    issue_date = models.DateField()
    valid_until = models.DateField()
    terms_en = models.TextField(blank=True, default="")
    terms_ar = models.TextField(blank=True, default="")
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    gross_minor = models.BigIntegerField(default=0)
    discount_minor = models.BigIntegerField(default=0)
    tax_minor = models.BigIntegerField(default=0)
    total_minor = models.BigIntegerField(default=0)
    effective_discount_bp = models.PositiveIntegerField(default=0)
    owner = TenantForeignKey("iam.Membership", related_name="+")
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    author = TenantForeignKey("iam.Membership", related_name="+")
    submitted_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    approved_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    review_comment = models.TextField(blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by_name = models.CharField(max_length=200, blank=True, default="")
    decision_comment = models.TextField(blank=True, default="")
    version_lock = models.PositiveIntegerField(default=1)  # optimistic concurrency (If-Match)
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "number", "version"], name="commercial_proposal_number"),
            models.CheckConstraint(condition=models.Q(status__in=PROPOSAL_STATUSES), name="commercial_proposal_status"),
        ]


class ProposalLine(TenantModel):
    proposal = TenantForeignKey(Proposal, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    service = TenantForeignKey(Service, null=True, blank=True, related_name="+")
    description_en = models.CharField(max_length=500, blank=True, default="")
    description_ar = models.CharField(max_length=500, blank=True, default="")
    unit = models.CharField(max_length=12, choices=_choices(UNITS))
    quantity = Quantity()
    unit_price_minor = models.BigIntegerField()
    list_price_minor = models.BigIntegerField(null=True, blank=True)  # the rate-card price, when one applied
    discount_bp = models.PositiveIntegerField(default=0)
    tax_code = TenantForeignKey("finance.TaxCode", null=True, blank=True, related_name="+")
    tax_bp = models.PositiveIntegerField(default=0)
    gross_minor = models.BigIntegerField(default=0)
    discount_minor = models.BigIntegerField(default=0)
    tax_minor = models.BigIntegerField(default=0)
    total_minor = models.BigIntegerField(default=0)


class AcceptanceToken(TenantModel):
    """A single-use client decision link (proposals and change orders) until the client portal exists. Only the
    hash is stored; the decision records who, when, from where."""

    target_type = models.CharField(max_length=20)  # "proposal" | "change_order"
    target_id = models.UUIDField()
    token_hash = models.CharField(max_length=64, unique=True)
    email = models.CharField(max_length=254)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    decision = models.CharField(max_length=10, blank=True, default="")
    signer_name = models.CharField(max_length=200, blank=True, default="")
    comment = models.TextField(blank=True, default="")
    ip = models.CharField(max_length=64, blank=True, default="")
    user_agent = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(default=clock.now)


# agreements ------------------------------------------------------------------------------------------------------


class Agreement(TenantModel):
    number = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    company = TenantForeignKey("crm.Company", related_name="+")
    legal_entity = TenantForeignKey("finance.LegalEntity", related_name="+")
    opportunity = TenantForeignKey("crm.Opportunity", null=True, blank=True, related_name="+")
    proposal = TenantForeignKey(Proposal, null=True, blank=True, related_name="+")
    kind = models.CharField(max_length=10, choices=_choices(AGREEMENT_TYPES))
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=12, choices=_choices(AGREEMENT_STATUSES), default="draft")
    current_version = models.PositiveIntegerField(default=1)
    version_lock = models.PositiveIntegerField(default=1)  # ETag for every change to the agreement or its draft
    owner = TenantForeignKey("iam.Membership", related_name="+")
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "number"], name="commercial_agreement_number"),
            # L-8: one agreement per proposal; L-9: one per opportunity.
            models.UniqueConstraint(
                fields=["organization", "proposal"], condition=models.Q(proposal__isnull=False),
                name="commercial_agreement_one_per_proposal",
            ),
            models.UniqueConstraint(
                fields=["organization", "opportunity"], condition=models.Q(opportunity__isnull=False),
                name="commercial_agreement_one_per_opportunity",
            ),
            models.CheckConstraint(condition=models.Q(kind__in=AGREEMENT_TYPES), name="commercial_agreement_kind"),
        ]  # fmt: skip


class AgreementVersion(TenantModel):
    """The terms. Immutable once approved (L-10, SOD-5): changes come only through a change order."""

    agreement = TenantForeignKey(Agreement, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=_choices(VERSION_STATUSES), default="draft")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    auto_renew = models.BooleanField(default=False)
    renewal_notice_days = models.PositiveSmallIntegerField(default=30)
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    terms_en = models.TextField(blank=True, default="")
    terms_ar = models.TextField(blank=True, default="")
    gross_minor = models.BigIntegerField(default=0)
    discount_minor = models.BigIntegerField(default=0)
    tax_minor = models.BigIntegerField(default=0)
    total_minor = models.BigIntegerField(default=0)
    # Retainer terms (kind = retainer): a fee per period, allowance lines, rollover and overage.
    retainer_fee_minor = models.BigIntegerField(null=True, blank=True)
    rollover_rule = models.CharField(max_length=6, choices=_choices(ROLLOVER_RULES), default="none")
    rollover_cap = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    overage_rate_minor = models.BigIntegerField(null=True, blank=True)
    change_order = TenantForeignKey("ChangeOrder", null=True, blank=True, related_name="+")
    submitted_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    approved_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "agreement", "number"], name="commercial_version_uniq"),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date")),
                name="commercial_version_dates",
            ),
        ]


class AgreementLine(TenantModel):
    version = TenantForeignKey(AgreementVersion, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    service = TenantForeignKey(Service, null=True, blank=True, related_name="+")
    description_en = models.CharField(max_length=500, blank=True, default="")
    description_ar = models.CharField(max_length=500, blank=True, default="")
    unit = models.CharField(max_length=12, choices=_choices(UNITS))
    quantity = Quantity()
    unit_price_minor = models.BigIntegerField()
    discount_bp = models.PositiveIntegerField(default=0)
    tax_code = TenantForeignKey("finance.TaxCode", null=True, blank=True, related_name="+")
    tax_bp = models.PositiveIntegerField(default=0)
    gross_minor = models.BigIntegerField(default=0)
    discount_minor = models.BigIntegerField(default=0)
    tax_minor = models.BigIntegerField(default=0)
    total_minor = models.BigIntegerField(default=0)
    allowance = models.BooleanField(default=False)  # retainer: this line is a per-period allowance


class BillingItem(TenantModel):
    version = TenantForeignKey(AgreementVersion, on_delete=models.CASCADE, related_name="billing")
    due_date = models.DateField()
    description = models.CharField(max_length=300)
    amount_minor = models.BigIntegerField()  # including tax: a fixed agreement's items add up to its total
    # What billed it (S1.7). Later versions of the agreement copy it with the item, so it is never billed twice.
    billed_ref = models.UUIDField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(amount_minor__gte=0), name="commercial_billing_positive"),
        ]


# change orders -----------------------------------------------------------------------------------------------------


class ChangeOrder(TenantModel):
    agreement = TenantForeignKey(Agreement, related_name="change_orders")
    number = models.CharField(max_length=40)
    base_version = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    reason = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=_choices(CHANGE_ORDER_STATUSES), default="draft")
    delta_total_minor = models.BigIntegerField(default=0)
    billing_date = models.DateField(null=True, blank=True)
    author = TenantForeignKey("iam.Membership", related_name="+")
    approved_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    review_comment = models.TextField(blank=True, default="")
    decided_by_name = models.CharField(max_length=200, blank=True, default="")
    applied_version = models.PositiveIntegerField(null=True, blank=True)
    version_lock = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "number"], name="commercial_change_order_number"),
        ]


class ChangeOrderLine(TenantModel):
    """A scope change: a new line, or more or fewer units of an existing service (negative quantity reduces)."""

    change_order = TenantForeignKey(ChangeOrder, on_delete=models.CASCADE, related_name="lines")
    service = TenantForeignKey(Service, null=True, blank=True, related_name="+")
    description_en = models.CharField(max_length=500, blank=True, default="")
    description_ar = models.CharField(max_length=500, blank=True, default="")
    unit = models.CharField(max_length=12, choices=_choices(UNITS))
    quantity_delta = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price_minor = models.BigIntegerField()
    tax_code = TenantForeignKey("finance.TaxCode", null=True, blank=True, related_name="+")
    allowance = models.BooleanField(default=False)
