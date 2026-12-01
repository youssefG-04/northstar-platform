from kernel.jobs import tenant_task

from .scanner import ScannerUnavailable


@tenant_task(
    "files.scan",
    autoretry_for=(ScannerUnavailable,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=30,
)
def scan_file(file_id: str) -> str | None:
    import uuid

    from .services import run_scan

    file = run_scan(uuid.UUID(file_id))
    return file.status if file else None
