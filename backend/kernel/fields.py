"""Tenant-safe relations (spike rule R-3).

A TenantForeignKey has no single-column database constraint. Its migration MUST add the composite constraint
(organization_id, <column>) REFERENCES parent (organization_id, id) with kernel.migration_ops.composite_fk, so a row
can never point at another tenant's parent. The architecture tests fail on any single-column FK between tenant tables.
"""

from typing import Any

from django.db import models


class TenantForeignKey(models.ForeignKey[Any, Any]):
    tenant_composite = True

    def __init__(self, to: Any, on_delete: Any = models.PROTECT, **kwargs: Any) -> None:
        kwargs["db_constraint"] = False
        kwargs["db_index"] = False  # composite_fk creates the (organization_id, column) index
        super().__init__(to, on_delete=on_delete, **kwargs)

    def deconstruct(self) -> Any:
        name, path, args, kwargs = super().deconstruct()
        kwargs.pop("db_constraint", None)
        kwargs.pop("db_index", None)
        return name, path, args, kwargs
