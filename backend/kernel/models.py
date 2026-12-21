"""Kernel persistence: the tenant base model and platform tables (outbox, idempotency keys, audit log)."""

from collections.abc import Iterable
from typing import Any, ClassVar

from django.db import models

from . import clock
from .ids import uuid7
from .tenancy import require_organization_id

# The tenant root lives in the tenancy context; referenced by label so the kernel never imports a context.
TENANT_MODEL = "tenancy.Organization"


class TenantManager[M: models.Model](models.Manager[M]):
    """Rows are already scoped by row-level security; this only stamps the tenant on bulk inserts,
    which bypass Model.save()."""

    def bulk_create(self, objs: Iterable[M], *args: Any, **kwargs: Any) -> list[M]:
        objs = list(objs)
        if any(getattr(obj, "organization_id", None) is None for obj in objs):
            organization_id = require_organization_id(self.db)
            for obj in objs:
                if getattr(obj, "organization_id", None) is None:
                    obj.organization_id = organization_id  # type: ignore[attr-defined]
        return super().bulk_create(objs, *args, **kwargs)


class TenantModel(models.Model):
    """Base for every tenant-owned table (DATABASE_ARCHITECTURE §2; rules R-1, R-3, R-4).

    - UUIDv7 primary key (time-ordered, so keyset pagination on id is chronological).
    - organization filled from the transaction's tenant context, never from client input.
    - UNIQUE (organization_id, id): the target of composite foreign keys and the tenant-leading index for lists.
    - Its migration must call kernel.migration_ops.enable_tenant_rls (architecture tests enforce it).
    """

    # False for tables the application role may not SELECT (write-only outbox); used by the isolation suite.
    app_role_can_select: ClassVar[bool] = True

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    organization = models.ForeignKey(
        TENANT_MODEL, on_delete=models.PROTECT, related_name="+", editable=False, db_index=False
    )

    objects = TenantManager()

    class Meta:
        abstract = True
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(fields=["organization", "id"], name="%(app_label)s_%(class)s_org_id_key"),
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.organization_id is None:
            self.organization_id = require_organization_id(kwargs.get("using") or "default")
        super().save(*args, **kwargs)


class OutboxEvent(TenantModel):
    """Transactional outbox (BACKEND_ARCHITECTURE §6). The application role may only INSERT;
    the relay reads with the owner role, FOR UPDATE SKIP LOCKED, at-least-once delivery."""

    app_role_can_select: ClassVar[bool] = False

    event_type = models.CharField(max_length=120)
    payload = models.JSONField(default=dict)
    occurred_at = models.DateTimeField(default=clock.now)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        indexes: ClassVar[list[Any]] = [
            models.Index(
                fields=["id"], name="kernel_outbox_pending_idx", condition=models.Q(published_at__isnull=True)
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} {self.id}"


class IdempotencyKey(TenantModel):
    """Stored outcome of a mutating request keyed by (organization, key, endpoint) (API_DESIGN idempotency)."""

    key = models.CharField(max_length=200)
    endpoint = models.CharField(max_length=200)
    fingerprint = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField(null=True)
    response = models.JSONField(null=True)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "key", "endpoint"], name="kernel_idempotency_key_uniq"),
        ]

    def __str__(self) -> str:
        return f"{self.endpoint} {self.key}"


class AuditEvent(TenantModel):
    """Append-only audit log (SECURITY_ARCHITECTURE §7). The application role has INSERT and SELECT only."""

    occurred_at = models.DateTimeField(default=clock.now)
    actor_id = models.UUIDField(null=True, blank=True)
    action = models.CharField(max_length=120)
    target_type = models.CharField(max_length=120)
    target_id = models.CharField(max_length=64)
    changes = models.JSONField(default=dict)
    request_id = models.CharField(max_length=64, blank=True, default="")

    def __str__(self) -> str:
        return f"{self.action} {self.target_type}:{self.target_id}"


class ProcessedEvent(TenantModel):
    """(event, handler) pairs already applied: makes at-least-once delivery effectively once per handler."""

    event_id = models.UUIDField()
    handler = models.CharField(max_length=200)
    processed_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "event_id", "handler"], name="kernel_processedevent_uniq"),
        ]

    def __str__(self) -> str:
        return f"{self.event_id} {self.handler}"


class FailedJob(models.Model):
    """A background job that gave up: every retry failed (ADR-0007, "retries and dead letters").

    Celery acknowledges a task that raised once its retries are spent, so the broker's dead-letter queue never sees
    it; this table is where it goes instead. A global table, reviewed (tests/test_architecture.py GLOBAL_TABLES): the
    worker writes it as the owner role and only the owner role reads it (`manage.py failed_jobs`); the application role
    has no access, because a job's arguments are kept so the job can be sent again.
    """

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    task = models.CharField(max_length=200)
    task_id = models.CharField(max_length=64, blank=True, default="")
    args = models.JSONField(default=list)
    kwargs = models.JSONField(default=dict)
    organization_ref = models.UUIDField(null=True, blank=True)  # not organization_id: not a tenant table
    error = models.TextField(blank=True, default="")  # the exception's type and scrubbed message
    failed_at = models.DateTimeField(default=clock.now)
    retried_at = models.DateTimeField(null=True, blank=True)
    dismissed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes: ClassVar[list[Any]] = [models.Index(fields=["failed_at"], name="kernel_failedjob_failed_at")]

    def __str__(self) -> str:
        return f"{self.task} {self.task_id}"
