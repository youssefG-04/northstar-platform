"""Organizational units, home-unit placements and leadership (ADR-0029). Placements and leaderships are
effective-dated: changes close a row and open another, so history is kept and nothing is overwritten."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.tree import FUNCTIONS, KINDS, LEADERSHIP_KINDS


class OrgUnit(TenantModel):
    kind = models.CharField(max_length=12, choices=[(k, k.title()) for k in KINDS])
    function = models.CharField(max_length=12, blank=True, default="")
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    parent = TenantForeignKey("self", null=True, blank=True, related_name="children")
    path = models.CharField(max_length=400)  # "/<root id>/.../<own id>/"
    depth = models.PositiveSmallIntegerField(default=1)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "path"], name="org_orgunit_path_uniq"),
            models.CheckConstraint(condition=models.Q(kind__in=KINDS), name="org_orgunit_kind_valid"),
            models.CheckConstraint(condition=models.Q(function__in=FUNCTIONS), name="org_orgunit_function_valid"),
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="org_orgunit_has_a_name"),
        ]
        indexes: ClassVar[list[Any]] = [
            # Subtree queries are prefix matches on the path.
            models.Index(fields=["path"], opclasses=["varchar_pattern_ops"], name="org_unit_path_idx"),
        ]


class UnitMembership(TenantModel):
    """A person's home unit. One current placement per person; the history stays."""

    unit = TenantForeignKey(OrgUnit, related_name="placements")
    membership = TenantForeignKey("iam.Membership", related_name="+")
    starts_at = models.DateTimeField(default=clock.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    placed_by = TenantForeignKey("iam.Membership", related_name="+")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "membership"],
                condition=models.Q(ends_at__isnull=True),
                name="org_unitmembership_one_current",
            ),
        ]


class UnitLeadership(TenantModel):
    """Who leads a unit: leads (open-ended) and delegates (time-boxed, at most 30 days, never re-delegated)."""

    unit = TenantForeignKey(OrgUnit, related_name="leaderships")
    membership = TenantForeignKey("iam.Membership", related_name="+")
    kind = models.CharField(max_length=10, choices=[(k, k.title()) for k in LEADERSHIP_KINDS], default="lead")
    starts_at = models.DateTimeField(default=clock.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    delegated_from = TenantForeignKey("self", null=True, blank=True, related_name="delegations")
    granted_by = TenantForeignKey("iam.Membership", related_name="+")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(kind__in=LEADERSHIP_KINDS), name="org_leadership_kind_valid"),
            models.CheckConstraint(
                condition=models.Q(kind="lead") | models.Q(ends_at__isnull=False),
                name="org_delegation_has_an_end",
            ),
            models.CheckConstraint(
                condition=models.Q(ends_at__isnull=True) | models.Q(ends_at__gt=models.F("starts_at")),
                name="org_leadership_ends_after_start",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "membership", "ends_at"], name="org_leadership_member_idx"),
        ]
