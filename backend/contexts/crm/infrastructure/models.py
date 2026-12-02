"""Companies and contacts (DOMAIN_MODEL §3.4; DATABASE_ARCHITECTURE §3).

Duplicate keys are enforced by partial unique indexes per tenant, so two concurrent requests cannot both create
the same company or contact; the application checks first only to name the existing record in its answer.
"""

from typing import Any, ClassVar

from django.contrib.postgres.indexes import GinIndex
from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.activities import KINDS as ACTIVITY_KINDS
from ..domain.activities import STATUSES as ACTIVITY_STATUSES
from ..domain.custom_fields import ENTITIES as CUSTOM_ENTITIES
from ..domain.custom_fields import KINDS as CUSTOM_KINDS
from ..domain.pipeline import LEAD_STATUSES, OUTCOMES, PRIORITIES
from ..domain.records import CHANNELS, LIFECYCLES


def _unique_when_set(model: str, column: str) -> models.UniqueConstraint:
    return models.UniqueConstraint(
        fields=["organization", column],
        condition=~models.Q(**{column: ""}),
        name=f"crm_{model}_{column}_uniq",
    )


class Company(TenantModel):
    name_en = models.CharField(max_length=200, blank=True, default="")
    name_ar = models.CharField(max_length=200, blank=True, default="")
    lifecycle = models.CharField(max_length=12, choices=[(v, v.title()) for v in LIFECYCLES], default="prospect")
    industry = models.CharField(max_length=100, blank=True, default="")
    website = models.CharField(max_length=255, blank=True, default="")
    email = models.CharField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    tax_id = models.CharField(max_length=40, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    owner = TenantForeignKey("iam.Membership", related_name="+")
    account_manager = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    # The owner's home unit when the owner was assigned (ADR-0029). Hierarchical scopes filter on it; it changes only
    # by reassignment or by an explicit move of the owner with "records follow". NULL = unassigned.
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    # Derived by the domain layer (normalize.py); never written by clients.
    domain = models.CharField(max_length=255, blank=True, default="")
    name_en_key = models.CharField(max_length=200, blank=True, default="")
    name_ar_key = models.CharField(max_length=200, blank=True, default="")
    search_text = models.TextField(blank=True, default="")
    custom = models.JSONField(default=dict, blank=True)
    # Archived companies stay for history (business records are never deleted). A merged company points at the
    # company it was merged into and gives up its duplicate keys, so the survivor owns them.
    archived_at = models.DateTimeField(null=True, blank=True)
    merged_into = TenantForeignKey("self", null=True, blank=True, related_name="+")
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="crm_company_has_a_name"),
            models.CheckConstraint(condition=models.Q(lifecycle__in=LIFECYCLES), name="crm_company_lifecycle_valid"),
            _unique_when_set("company", "name_en_key"),
            _unique_when_set("company", "name_ar_key"),
            _unique_when_set("company", "domain"),
            _unique_when_set("company", "tax_id"),
        ]
        indexes: ClassVar[list[Any]] = [
            # Owner and account-manager lookups use the (organization_id, column) indexes from composite_fk.
            GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"], name="crm_company_search_trgm"),
        ]


class Contact(TenantModel):
    company = TenantForeignKey(Company, related_name="contacts")
    name = models.CharField(max_length=200)
    job_title = models.CharField(max_length=120, blank=True, default="")
    email = models.CharField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    phone_key = models.CharField(max_length=20, blank=True, default="")
    preferred_channel = models.CharField(
        max_length=12, choices=[(v, v.title()) for v in CHANNELS], blank=True, default=""
    )
    notes = models.TextField(blank=True, default="")
    search_text = models.TextField(blank=True, default="")
    custom = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name=""), name="crm_contact_has_a_name"),
            _unique_when_set("contact", "email"),
            _unique_when_set("contact", "phone_key"),
        ]
        indexes: ClassVar[list[Any]] = [
            GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"], name="crm_contact_search_trgm"),
            models.Index(fields=["organization", "company", "id"], name="crm_contact_company_idx"),
        ]


# Sales configuration --------------------------------------------------------------------------------------------


class Pipeline(TenantModel):
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    position = models.PositiveSmallIntegerField(default=0)
    is_default = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization"], condition=models.Q(is_default=True), name="crm_pipeline_one_default"
            ),
        ]


class Stage(TenantModel):
    pipeline = TenantForeignKey(Pipeline, related_name="stages")
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    position = models.PositiveSmallIntegerField(default=0)
    probability = models.PositiveSmallIntegerField(default=0)
    outcome = models.CharField(max_length=6, choices=[(o, o.title()) for o in OUTCOMES], default="open")
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(outcome__in=OUTCOMES), name="crm_stage_outcome_valid"),
            models.CheckConstraint(condition=models.Q(probability__lte=100), name="crm_stage_probability_range"),
        ]


class LeadSource(TenantModel):
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    archived_at = models.DateTimeField(null=True, blank=True)


class CustomFieldDefinition(TenantModel):
    entity = models.CharField(max_length=20, choices=[(e, e) for e in CUSTOM_ENTITIES])
    key = models.CharField(max_length=40)
    kind = models.CharField(max_length=10, choices=[(k, k) for k in CUSTOM_KINDS])
    label_en = models.CharField(max_length=120, blank=True, default="")
    label_ar = models.CharField(max_length=120, blank=True, default="")
    options = models.JSONField(default=list, blank=True)  # [{"value": code, "en": label, "ar": label}]
    required = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "entity", "key"], name="crm_customfield_key_uniq"),
        ]


# Leads, opportunities, activities -------------------------------------------------------------------------------


class Lead(TenantModel):
    name = models.CharField(max_length=200)
    company_name = models.CharField(max_length=200, blank=True, default="")
    contact_name = models.CharField(max_length=200, blank=True, default="")
    email = models.CharField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    phone_key = models.CharField(max_length=20, blank=True, default="")
    industry = models.CharField(max_length=100, blank=True, default="")
    source = TenantForeignKey(LeadSource, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=14, choices=[(s, s.title()) for s in LEAD_STATUSES], default="new")
    priority = models.CharField(max_length=8, blank=True, default="", choices=[(p, p or "-") for p in PRIORITIES])
    value_minor = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=3)
    interested_services = models.JSONField(default=list, blank=True)
    next_followup = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    custom = models.JSONField(default=dict, blank=True)
    owner = TenantForeignKey("iam.Membership", related_name="+")
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    converted_opportunity = TenantForeignKey("Opportunity", null=True, blank=True, related_name="+")
    converted_at = models.DateTimeField(null=True, blank=True)
    search_text = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(status__in=LEAD_STATUSES), name="crm_lead_status_valid"),
            models.CheckConstraint(condition=models.Q(value_minor__gte=0), name="crm_lead_value_not_negative"),
            # L-3: converted exactly once, and converted means a linked opportunity.
            models.CheckConstraint(
                condition=models.Q(status="converted", converted_opportunity__isnull=False)
                | (~models.Q(status="converted") & models.Q(converted_opportunity__isnull=True)),
                name="crm_lead_converted_consistent",
            ),
            _unique_when_set("lead", "email"),
            _unique_when_set("lead", "phone_key"),
        ]
        indexes: ClassVar[list[Any]] = [
            GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"], name="crm_lead_search_trgm"),
        ]


class Opportunity(TenantModel):
    name = models.CharField(max_length=200)
    company = TenantForeignKey(Company, related_name="opportunities")
    contact = TenantForeignKey(Contact, null=True, blank=True, related_name="+")
    pipeline = TenantForeignKey(Pipeline, related_name="+")
    stage = TenantForeignKey(Stage, related_name="+")
    probability = models.PositiveSmallIntegerField(default=0)
    value_minor = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=3)
    expected_close = models.DateField(null=True, blank=True)
    actual_close = models.DateField(null=True, blank=True)
    lost_reason = models.TextField(blank=True, default="")
    services = models.JSONField(default=list, blank=True)
    competitors = models.CharField(max_length=500, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    custom = models.JSONField(default=dict, blank=True)
    owner = TenantForeignKey("iam.Membership", related_name="+")
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    # The team credited with the outcome, stamped when the opportunity closes (historical reporting after moves).
    closed_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    closed_owner = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    lead = TenantForeignKey(Lead, null=True, blank=True, related_name="+")
    # L-5: set by the commercial module (S1.4) when an agreement is created from this opportunity.
    agreement_ref = models.UUIDField(null=True, blank=True)
    converted_at = models.DateTimeField(null=True, blank=True)
    search_text = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(value_minor__gte=0), name="crm_opportunity_value_not_negative"),
            models.CheckConstraint(condition=models.Q(probability__lte=100), name="crm_opportunity_probability_range"),
        ]
        indexes: ClassVar[list[Any]] = [
            GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"], name="crm_opportunity_search_trgm"),
            models.Index(fields=["organization", "stage", "id"], name="crm_opportunity_stage_idx"),
        ]


class Activity(TenantModel):
    kind = models.CharField(max_length=10, choices=[(k, k.title()) for k in ACTIVITY_KINDS])
    subject = models.CharField(max_length=200)
    due_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=[(s, s.title()) for s in ACTIVITY_STATUSES], default="open")
    done_at = models.DateTimeField(null=True, blank=True)
    outcome = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    company = TenantForeignKey(Company, null=True, blank=True, related_name="activities")
    contact = TenantForeignKey(Contact, null=True, blank=True, related_name="activities")
    lead = TenantForeignKey(Lead, null=True, blank=True, related_name="activities")
    opportunity = TenantForeignKey(Opportunity, null=True, blank=True, related_name="activities")
    owner = TenantForeignKey("iam.Membership", related_name="+")
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(kind__in=ACTIVITY_KINDS), name="crm_activity_kind_valid"),
            models.CheckConstraint(condition=models.Q(status__in=ACTIVITY_STATUSES), name="crm_activity_status_valid"),
            models.CheckConstraint(
                condition=models.Q(company__isnull=False)
                | models.Q(contact__isnull=False)
                | models.Q(lead__isnull=False)
                | models.Q(opportunity__isnull=False),
                name="crm_activity_linked",
            ),
        ]


class SalesTarget(TenantModel):
    """A monthly sales target for one unit or one person (never both), in one currency."""

    month = models.DateField()  # first day of the month
    unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    member = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    set_by = TenantForeignKey("iam.Membership", related_name="+")
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=(models.Q(unit__isnull=False) & models.Q(member__isnull=True))
                | (models.Q(unit__isnull=True) & models.Q(member__isnull=False)),
                name="crm_target_one_subject",
            ),
            models.CheckConstraint(condition=models.Q(amount_minor__gte=0), name="crm_target_not_negative"),
            models.UniqueConstraint(
                fields=["organization", "month", "unit", "currency"],
                condition=models.Q(unit__isnull=False),
                name="crm_target_unit_uniq",
            ),
            models.UniqueConstraint(
                fields=["organization", "month", "member", "currency"],
                condition=models.Q(member__isnull=False),
                name="crm_target_member_uniq",
            ),
        ]
