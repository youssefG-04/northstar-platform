from kernel.jobs import tenant_task


@tenant_task("lifecycle.export", acks_late=True)
def build_export(export_id: str) -> str | None:
    """Build the organization's export (FR-TEN-05). Idempotent: delivery is at least once."""
    import uuid

    from .application.exports import build

    export = build(uuid.UUID(export_id))
    return export.status if export else None
