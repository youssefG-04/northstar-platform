"""Identity and access (DOMAIN_MODEL §3.2; DATABASE_ARCHITECTURE §2).

Identity is GLOBAL (a login that may hold memberships in several organizations); it is the Django user that allauth
authenticates. Everything that grants rights is TENANT-OWNED and protected by row-level security.
"""

from typing import Any, ClassVar

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models.functions import Lower

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.ids import uuid7
from kernel.models import TenantModel


class IdentityManager(BaseUserManager["Identity"]):
    def create_user(self, email: str, password: str | None = None, **extra: Any) -> "Identity":
        identity = self.model(email=self.normalize_email(email).lower(), **extra)
        identity.set_password(password)
        identity.save(using=self._db)
        return identity


class Identity(AbstractBaseUser):
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    email = models.EmailField(max_length=254, unique=True)  # stored lower-case; see constraint below
    name = models.CharField(max_length=200, blank=True)
    locale = models.CharField(max_length=5, default="en", choices=[("en", "English"), ("ar", "العربية")])
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=clock.now)
    # Northstar staff who may be granted support access to an organization (SOD-7). Set with `manage.py
    # support_operator`; it opens nothing by itself: the organization's Owner approves each access.
    is_operator = models.BooleanField(default=False)

    objects = IdentityManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(Lower("email"), name="iam_identity_email_ci_uniq"),
        ]

    def __str__(self) -> str:
        return self.email


class Membership(TenantModel):
    class Type(models.TextChoices):
        STAFF = "staff"
        CONTRACTOR = "contractor"
        CLIENT = "client"
        SUPPORT = "support"  # break-glass (SOD-7): a Northstar operator, read-only, while an approved access lasts

    class Status(models.TextChoices):
        ACTIVE = "active"
        SUSPENDED = "suspended"
        LEFT = "left"

    identity = models.ForeignKey(Identity, on_delete=models.PROTECT, related_name="+")
    type = models.CharField(max_length=12, choices=Type.choices, default=Type.STAFF)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    # Bumped on every change of roles, classes or status; sessions bound to an older version end (ST-AUTHN-06).
    authz_version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "identity"], name="iam_membership_identity_uniq"),
        ]

    def __str__(self) -> str:
        return f"{self.type} {self.id}"


class RoleTemplate(TenantModel):
    """A tenant's copy of a role. Seeded from the catalogue when the organization is created (USER_ROLES §3, §5)."""

    key = models.SlugField(max_length=60)
    name_en = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120)
    member_type = models.CharField(max_length=12, choices=Membership.Type.choices)
    privileged = models.BooleanField(default=False)
    is_system = models.BooleanField(default=True)
    classes = ArrayField(models.CharField(max_length=4), default=list, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "key"], name="iam_roletemplate_key_uniq"),
        ]

    def __str__(self) -> str:
        return self.key


class RoleTemplateGrant(TenantModel):
    template = TenantForeignKey(RoleTemplate, on_delete=models.CASCADE, related_name="grants")
    permission = models.CharField(max_length=80)
    scope = models.CharField(max_length=8)
    configurable = models.BooleanField(default=False)
    note = models.CharField(max_length=120, blank=True, default="")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "template", "permission", "scope"], name="iam_roletemplategrant_uniq"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.permission}@{self.scope}"


class MembershipRole(TenantModel):
    membership = TenantForeignKey(Membership, on_delete=models.CASCADE, related_name="roles")
    template = TenantForeignKey(RoleTemplate, related_name="+")
    granted_by = TenantForeignKey(Membership, null=True, related_name="+")
    granted_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "membership", "template"], name="iam_membershiprole_uniq"),
        ]

    def __str__(self) -> str:
        return f"{self.membership_id}:{self.template_id}"


class MembershipClassGrant(TenantModel):
    membership = TenantForeignKey(Membership, on_delete=models.CASCADE, related_name="class_grants")
    data_class = models.CharField(max_length=4)
    granted_by = TenantForeignKey(Membership, null=True, related_name="+")
    granted_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "membership", "data_class"], name="iam_classgrant_uniq"),
        ]

    def __str__(self) -> str:
        return f"{self.membership_id}:{self.data_class}"


class Invitation(TenantModel):
    email = models.EmailField(max_length=254)
    member_type = models.CharField(max_length=12, choices=Membership.Type.choices, default=Membership.Type.STAFF)
    role_keys = ArrayField(models.SlugField(max_length=60), default=list)
    token_hash = models.CharField(max_length=64, unique=True)
    invited_by = TenantForeignKey(Membership, related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    membership = TenantForeignKey(Membership, null=True, related_name="+")

    def __str__(self) -> str:
        return f"invitation {self.id}"


class PrivilegedGrantRequest(TenantModel):
    """SOD-2: with two or more Owners, a privileged grant waits for a second Owner."""

    class Status(models.TextChoices):
        PENDING = "pending"
        CONFIRMED = "confirmed"
        REJECTED = "rejected"

    membership = TenantForeignKey(Membership, related_name="+")
    template = TenantForeignKey(RoleTemplate, related_name="+")
    requested_by = TenantForeignKey(Membership, related_name="+")
    decided_by = TenantForeignKey(Membership, null=True, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(default=clock.now)
    decided_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"privileged grant {self.id} ({self.status})"


class SupportAccess(TenantModel):
    """Break-glass support access (FR-IAM-06, SOD-7). A Northstar operator asks, with a reason and at most 72 hours;
    the Owner approves (step-up) or declines; while it lasts the operator holds a read-only support membership and
    every read is in the organization's audit log. The Owner can revoke it at any time."""

    class Status(models.TextChoices):
        REQUESTED = "requested"
        DECLINED = "declined"
        ACTIVE = "active"
        REVOKED = "revoked"
        ENDED = "ended"

    operator = models.ForeignKey(Identity, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=500)
    hours = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    requested_at = models.DateTimeField(default=clock.now)
    decided_by = TenantForeignKey(Membership, null=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    membership = TenantForeignKey(Membership, null=True, related_name="+")
    closed_by = TenantForeignKey(Membership, null=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(hours__gte=1, hours__lte=72), name="iam_support_access_hours"),
        ]

    def __str__(self) -> str:
        return f"support access {self.id} ({self.status})"
