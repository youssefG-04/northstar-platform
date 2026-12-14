"""The organization's export (S1.12 part 2; FR-TEN-05, N-20).

The Owner asks for it (step-up at the API); a worker builds the archive and keeps it in storage for KEEP_DAYS; the
Owner downloads it through a link valid for minutes. Asking, downloading and deleting are audited.

One at a time, and at most one an hour (ST-DOS-02, S1.13 part 3c): building reads every row of the organization, and
exports asked for back to back slowed the other organizations by a factor of four in PT-4. Within the hour after
an export is ready, asking again is refused (`export.too_soon`) and the ready one can be downloaded; a failed one
does not count.
"""

import hashlib
import logging
import os
import tempfile
import uuid
import zipfile
from datetime import date, timedelta
from typing import Any

from django.db import transaction

from contexts.files import services as files
from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem
from kernel.tenancy import require_organization_id

from ..domain.export import OPEN, archive_name, expires_at
from ..infrastructure.models import Export
from . import archive

log = logging.getLogger(__name__)
SHOWN = 10  # the most recent exports listed
EVERY = timedelta(hours=1)  # the least time between two exports


def recent() -> list[Export]:
    return list(Export.objects.order_by("-requested_at")[:SHOWN])


def request(actor: Actor) -> Export:
    """One export at a time: asking again while one is being built returns that one."""
    from ..tasks import build_export

    building = Export.objects.select_for_update().filter(status__in=OPEN).first()
    if building is not None:
        return building
    last = Export.objects.filter(status="ready", finished_at__isnull=False).order_by("-finished_at").first()
    if last is not None and last.finished_at is not None and clock.now() - last.finished_at < EVERY:
        after = last.finished_at + EVERY
        raise Problem("export.too_soon", extra={"available_at": after.isoformat()})
    export = Export(requested_by_id=actor.membership_id, requested_at=clock.now())
    export.save(force_insert=True)
    audit.record("organization.export.requested", "export", export.id, {}, actor_id=actor.identity_id)
    organization_id = str(actor.organization_id)
    transaction.on_commit(lambda: build_export.delay(str(export.id), organization_id=organization_id))
    return export


def build(export_id: uuid.UUID) -> Export | None:
    """Worker side; idempotent: an export already finished is left alone, one interrupted is built again."""
    export = Export.objects.select_for_update().filter(id=export_id).first()
    if export is None or export.status not in OPEN:
        return export
    organization_id = require_organization_id()
    key = files.export_key(organization_id, export.id)
    export.status = "running"
    export.save(update_fields=["status"])
    try:
        with transaction.atomic(), tempfile.TemporaryDirectory(prefix="ns-export-") as folder:
            path = os.path.join(folder, "export.zip")
            started = clock.now()
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zipped:
                manifest = archive.write(zipped, organization_id, started)
            files.keep_export(key, path)
            export.size_bytes = os.path.getsize(path)
            export.sha256 = _sha256(path)
            name = str(manifest["organization"]["name"])
            export.counts = _counts(manifest)
    except Exception:
        log.exception("organization export %s failed", export.id)
        _forget(key)
        export.status, export.error, export.finished_at = "failed", "lifecycle.export_failed", clock.now()
        export.save(update_fields=["status", "error", "finished_at"])
        audit.record("organization.export.failed", "export", export.id, {})
        return export
    export.status, export.storage_key, export.finished_at = "ready", key, clock.now()
    export.expires_at = expires_at(export.finished_at)
    export.filename = archive_name(name, clock.now().date())
    export.save(
        update_fields=[
            "status", "storage_key", "finished_at", "expires_at", "filename", "size_bytes", "sha256", "counts",
        ]
    )  # fmt: skip
    audit.record("organization.export.ready", "export", export.id, {"bytes": export.size_bytes})
    return export


def download(actor: Actor, export_id: uuid.UUID) -> str:
    """A link valid for minutes to an archive still kept (N-20: the link expires; every download is audited)."""
    export = Export.objects.filter(id=export_id).first()
    if export is None:
        raise Problem("not_found")
    if export.status != "ready" or export.expires_at is None or export.expires_at <= clock.now():
        raise Problem("state.invalid_transition", "This export is not available to download.")
    audit.record("organization.export.downloaded", "export", export.id, {}, actor_id=actor.identity_id)
    return files.export_url(export.storage_key, export.filename)


def expire(day: date) -> int:
    """Delete the archives kept past their time (daily). The rows stay, as the record of each export."""
    del day  # the clock decides, so an archive expires at the hour it was promised
    due = list(Export.objects.select_for_update().filter(status="ready", expires_at__lte=clock.now()))
    for export in due:
        if not _forget(export.storage_key):
            continue
        export.status, export.storage_key = "expired", ""
        export.save(update_fields=["status", "storage_key"])
        audit.record("organization.export.deleted", "export", export.id, {})
    return len(due)


def _forget(key: str) -> bool:
    """Deleting a missing object is not an error in S3; any other failure is logged and the next day tries again."""
    try:
        files.drop_export(key)
    except Exception:
        log.exception("could not delete export %s", key)
        return False
    return True


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _counts(manifest: dict[str, Any]) -> dict[str, int]:
    tables = manifest["tables"].values()
    return {
        "tables": len(manifest["tables"]),
        "rows": sum(int(t["rows"]) for t in tables),
        "files": sum(1 for f in manifest["files"] if not f.get("missing")),
        "missing_files": sum(1 for f in manifest["files"] if f.get("missing")),
        "people": int(manifest["people"]),
    }
