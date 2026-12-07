import uuid

from kernel.events import Event, subscribe
from kernel.jobs import tenant_task

ASK_AGAIN_SECONDS = 60


@subscribe("billing.einvoice_waiting")
def einvoice_waiting(event: Event) -> None:
    submit_einvoice.delay(event.payload["einvoice_id"], organization_id=str(event.organization_id))


@tenant_task("einvoice.submit", autoretry_for=(Exception,), retry_backoff=5, retry_backoff_max=900, max_retries=500)
def submit_einvoice(einvoice_id: str) -> str:
    """Retried for days while the provider cannot be reached: the submission just keeps waiting."""
    from kernel.tenancy import require_organization_id

    from .application import einvoices

    status = einvoices.submit(uuid.UUID(einvoice_id))
    if status == "sent":
        submit_einvoice.apply_async([einvoice_id], {"organization_id": str(require_organization_id())},
                                    countdown=ASK_AGAIN_SECONDS)  # fmt: skip
    return status
