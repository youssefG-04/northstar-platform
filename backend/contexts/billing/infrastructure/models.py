"""Invoice runs, invoices and their lines (S1.7). An issued invoice never changes (L-13): a database trigger refuses
it, whatever the application does."""

from typing import Any, ClassVar

from django.core.serializers.json import DjangoJSONEncoder
from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

INVOICE_STATUSES = ("draft", "issued", "void")
LINE_KINDS = ("schedule", "retainer", "overage", "time", "expense", "manual")
EINVOICE_STATUSES = ("waiting", "sent", "accepted", "rejected")  # sent: the authority has it
PAYMENT_METHODS = ("transfer", "cheque", "cash", "card", "wallet", "other")


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


class BillingSettings(TenantModel):
    # SOD-5: an invoice worth more than this (in the legal entity's currency) needs a second person. Empty: never.
    approval_threshold_minor = models.BigIntegerField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="billing_settings_one"),
        ]


class InvoiceRun(TenantModel):
    """One pass over the agreements of a legal entity: the drafts it proposed, and what it could not bill."""

    legal_entity = TenantForeignKey("finance.LegalEntity", related_name="+")
    through = models.DateField()
    kinds = models.JSONField(default=list, blank=True)
    company_ids = models.JSONField(default=list, blank=True)
    exceptions = models.JSONField(default=list, blank=True, encoder=DjangoJSONEncoder)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)


class Invoice(TenantModel):
    number = models.CharField(max_length=40, blank=True, default="")  # given when issued (N-5)
    run = TenantForeignKey(InvoiceRun, null=True, blank=True, related_name="invoices")
    legal_entity = TenantForeignKey("finance.LegalEntity", related_name="+")
    company = TenantForeignKey("crm.Company", related_name="+")
    agreement = TenantForeignKey("commercial.Agreement", related_name="+")
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=8, choices=_choices(INVOICE_STATUSES), default="draft")
    payment_terms_days = models.PositiveSmallIntegerField(default=30)
    issue_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    net_minor = models.BigIntegerField(default=0)
    tax_minor = models.BigIntegerField(default=0)
    total_minor = models.BigIntegerField(default=0)
    # N-7: frozen when issued; reports use them and keep the invoice's own currency and amounts.
    base_currency = models.CharField(max_length=3, blank=True, default="")
    fx_rate = models.DecimalField(max_digits=18, decimal_places=8, null=True, blank=True)
    fx_source = models.CharField(max_length=120, blank=True, default="")
    fx_date = models.DateField(null=True, blank=True)
    base_total_minor = models.BigIntegerField(null=True, blank=True)
    parties = models.JSONField(default=dict, blank=True)  # seller and buyer as they were when issued
    edited_by = TenantForeignKey("iam.Membership", related_name="+")  # who last set its amounts (SOD-5)
    approved_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    issued_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    issued_at = models.DateTimeField(null=True, blank=True)
    sent_to = models.CharField(max_length=254, blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)
    link_hash = models.CharField(max_length=64, blank=True, default="")  # the client's download link
    link_expires_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "legal_entity", "number"],
                condition=~models.Q(number=""),
                name="billing_invoice_number",
            ),
            models.CheckConstraint(
                condition=models.Q(status="issued", issue_date__isnull=False, fx_rate__isnull=False)
                & ~models.Q(number="")
                | models.Q(status__in=("draft", "void"), number=""),
                name="billing_invoice_issued",
            ),
            models.CheckConstraint(
                condition=models.Q(total_minor=models.F("net_minor") + models.F("tax_minor"), total_minor__gte=0),
                name="billing_invoice_totals",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "status", "-created_at"], name="billing_invoice_status_idx"),
        ]


class InvoiceLine(TenantModel):
    invoice = TenantForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    kind = models.CharField(max_length=8, choices=_choices(LINE_KINDS))
    # Where it comes from (FR-FIN-02): the mark left on the source, and for retainers the period, billed once.
    source_ref = models.UUIDField(null=True, blank=True)
    period_key = models.CharField(max_length=80, blank=True, default="")
    project = TenantForeignKey("delivery.Project", null=True, blank=True, related_name="+")
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True, default="")  # why a manual line is there
    description_en = models.CharField(max_length=500, blank=True, default="")
    description_ar = models.CharField(max_length=500, blank=True, default="")
    unit = models.CharField(max_length=12, default="item")
    quantity = models.DecimalField(max_digits=14, decimal_places=5)
    unit_price_minor = models.BigIntegerField()
    tax_included = models.BooleanField(default=False)  # the price is a total agreed including tax
    tax_code = TenantForeignKey("finance.TaxCode", null=True, blank=True, related_name="+")
    tax_bp = models.PositiveIntegerField(default=0)
    net_minor = models.BigIntegerField()
    tax_minor = models.BigIntegerField()
    total_minor = models.BigIntegerField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "period_key"], condition=~models.Q(period_key=""), name="billing_line_period"
            ),
            models.CheckConstraint(
                condition=models.Q(total_minor=models.F("net_minor") + models.F("tax_minor")),
                name="billing_line_totals",
            ),
            models.CheckConstraint(
                condition=models.Q(kind="manual", source_ref__isnull=True) & ~models.Q(reason="")
                | ~models.Q(kind="manual") & models.Q(source_ref__isnull=False),
                name="billing_line_source",
            ),
        ]


class InvoiceDocument(TenantModel):
    """The PDF of an issued invoice, kept as first produced (ADR-0030)."""

    invoice = TenantForeignKey(Invoice, related_name="documents")
    language = models.CharField(max_length=2)
    content = models.BinaryField()
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "invoice", "language"], name="billing_document_once"),
        ]


# money received and given back (S1.7b) ----------------------------------------------------------------------------


class Payment(TenantModel):
    """Money received from a client. What is not allocated to invoices is the client's credit."""

    legal_entity = TenantForeignKey("finance.LegalEntity", related_name="+")
    company = TenantForeignKey("crm.Company", related_name="+")
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField()
    received_on = models.DateField()
    method = models.CharField(max_length=10, choices=_choices(PAYMENT_METHODS))
    reference = models.CharField(max_length=80)
    note = models.CharField(max_length=300, blank=True, default="")
    void_reason = models.CharField(max_length=300, blank=True, default="")  # recorded by mistake
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(amount_minor__gt=0), name="billing_payment_positive"),
            # L-14: the same transfer is recorded once.
            models.UniqueConstraint(
                fields=["organization", "company", "reference"], condition=models.Q(void_reason=""),
                name="billing_payment_reference",
            ),
        ]  # fmt: skip


class Allocation(TenantModel):
    """The part of a payment that settles an invoice. A database trigger keeps it within both (L-14)."""

    payment = TenantForeignKey(Payment, on_delete=models.CASCADE, related_name="allocations")
    invoice = TenantForeignKey(Invoice, related_name="allocations")
    amount_minor = models.BigIntegerField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(amount_minor__gt=0), name="billing_allocation_positive"),
            models.UniqueConstraint(fields=["organization", "payment", "invoice"], name="billing_allocation_once"),
        ]


class CreditNote(TenantModel):
    """Takes back part of an issued invoice, or all of it (N-9). Issued at once, and never changed."""

    number = models.CharField(max_length=40)
    invoice = TenantForeignKey(Invoice, related_name="credit_notes")
    issue_date = models.DateField()
    reason = models.CharField(max_length=300)
    bill_again = models.BooleanField(default=False)  # the whole invoice: a later run bills its work again
    net_minor = models.BigIntegerField()
    tax_minor = models.BigIntegerField()
    total_minor = models.BigIntegerField()
    base_total_minor = models.BigIntegerField()  # at the invoice's exchange rate
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "number"], name="billing_credit_number"),
            models.CheckConstraint(
                condition=models.Q(total_minor=models.F("net_minor") + models.F("tax_minor"), total_minor__gt=0),
                name="billing_credit_totals",
            ),
        ]


class CreditLine(TenantModel):
    credit_note = TenantForeignKey(CreditNote, on_delete=models.CASCADE, related_name="lines")
    invoice_line = TenantForeignKey(InvoiceLine, related_name="credits")
    net_minor = models.BigIntegerField()
    tax_minor = models.BigIntegerField()
    total_minor = models.BigIntegerField()


class CreditDocument(TenantModel):
    """The PDF of a credit note, kept as first produced (ADR-0030)."""

    credit_note = TenantForeignKey(CreditNote, related_name="documents")
    language = models.CharField(max_length=2)
    content = models.BinaryField()
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "credit_note", "language"], name="billing_credit_doc_once"),
        ]


# e-invoicing (S1.8) -----------------------------------------------------------------------------------------------


class EInvoiceProfile(TenantModel):
    """What the tax authority knows a legal entity by. Invoices issued while it is on are registered there."""

    legal_entity = TenantForeignKey("finance.LegalEntity", related_name="+")
    enabled = models.BooleanField(default=False)
    activity_code = models.CharField(max_length=4)
    item_code = models.CharField(max_length=60)  # the EGS code registered for its services
    branch = models.CharField(max_length=20, default="0")
    governorate = models.CharField(max_length=100)
    city = models.CharField(max_length=100)
    street = models.CharField(max_length=200)
    building = models.CharField(max_length=100)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "legal_entity"], name="billing_einvoice_profile_one"),
        ]


class ClientTaxAddress(TenantModel):
    """A client's details that e-invoices need besides its name and tax number."""

    company = TenantForeignKey("crm.Company", related_name="+")
    kind = models.CharField(max_length=1, choices=_choices(("B", "P", "F")), default="B")
    country = models.CharField(max_length=2, default="EG")
    governorate = models.CharField(max_length=100)
    city = models.CharField(max_length=100)
    street = models.CharField(max_length=200)
    building = models.CharField(max_length=100)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "company"], name="billing_client_address_one"),
        ]


class EInvoice(TenantModel):
    """One submission of an invoice, or of a credit note, to the tax authority. A rejected one stays rejected (N-8): a
    corrected document is a new submission, and a document has one live submission at a time."""

    invoice = TenantForeignKey(Invoice, related_name="einvoices")
    credit_note = TenantForeignKey(CreditNote, null=True, blank=True, related_name="einvoices")
    status = models.CharField(max_length=8, choices=_choices(EINVOICE_STATUSES), default="waiting")
    document = models.JSONField(encoder=DjangoJSONEncoder)
    reference = models.CharField(max_length=80, blank=True, default="")  # the provider's
    authority_id = models.CharField(max_length=40, blank=True, default="")
    errors = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=clock.now)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "invoice"],
                condition=models.Q(credit_note__isnull=True) & ~models.Q(status="rejected"),
                name="billing_einvoice_one_live",
            ),
            models.UniqueConstraint(
                fields=["organization", "credit_note"],
                condition=models.Q(credit_note__isnull=False) & ~models.Q(status="rejected"),
                name="billing_ecredit_one_live",
            ),
            models.CheckConstraint(
                condition=models.Q(status="accepted") & ~models.Q(authority_id="")
                | ~models.Q(status="accepted") & models.Q(authority_id=""),
                name="billing_einvoice_accepted_id",
            ),
        ]
