"""Files application services (ADR-0009; BACKEND_ARCHITECTURE §9):
upload intent -> pre-signed POST (browser to S3) -> complete -> scan job -> available | quarantined | rejected.
Download: policy check -> signed URL valid at most 5 minutes, always as an attachment.
"""

import hashlib
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import transaction

from contexts.iam.policy import Actor
from kernel import audit, clock, entitlements, outbox
from kernel.ids import uuid7
from kernel.problems import Problem

from . import storage
from .access import policy_for
from .inspection import TRUSTED_RENDER_TYPES, Limits, check_declared, extension_of, inspect
from .models import File
from .scanner import scan


@dataclass(frozen=True)
class UploadIntent:
    file: File
    url: str
    fields: dict[str, Any]


def limits(max_bytes: int) -> Limits:
    return Limits(
        max_bytes=max_bytes,
        zip_max_uncompressed=settings.NS_FILE_ZIP_MAX_UNCOMPRESSED,
        zip_max_ratio=settings.NS_FILE_ZIP_MAX_RATIO,
        zip_max_entries=settings.NS_FILE_ZIP_MAX_ENTRIES,
    )


def create_intent(actor: Actor, name: str, content_type: str, size: int, context: str) -> UploadIntent:
    policy = policy_for(context)
    if policy is None:
        raise Problem("validation.invalid", errors=[{"field": "context", "code": "files.unknown_context"}])
    if not policy.can_upload(actor):
        raise Problem("policy.forbidden")
    name = name.strip().replace("/", "_").replace("\\", "_")[:255]
    problem = check_declared(name, content_type)
    if problem:
        raise Problem("validation.invalid", errors=[{"field": "name", "code": problem}])
    max_bytes = int(settings.NS_FILE_MAX_BYTES)
    if not 0 < size <= max_bytes:
        raise Problem("validation.invalid", errors=[{"field": "size", "code": "files.too_large"}])
    entitlements.require_room("storage", size)  # the plan's storage (FR-TEN-03)
    file_id = uuid7()
    file = File(
        id=file_id,
        context=context,
        original_name=name,
        extension=extension_of(name),
        declared_type=content_type,
        max_bytes=size,  # the policy pins the declared size as the upper bound
        storage_key=f"org/{actor.organization_id}/{context}/{file_id}",
        uploaded_by_id=actor.membership_id,
    )
    file.save(force_insert=True)
    post = storage.presigned_post(file.storage_key, content_type, size)
    audit.record("file.upload_intent", "file", file.id, {"context": context, "size": size}, actor_id=actor.identity_id)
    return UploadIntent(file, str(post["url"]), dict(post["fields"]))


def _own_pending(actor: Actor, file_id: uuid.UUID) -> File:
    file = File.objects.select_for_update().filter(id=file_id).first()
    if file is None or file.uploaded_by_id != actor.membership_id:
        raise Problem("not_found")
    return file


def complete(actor: Actor, file_id: uuid.UUID) -> File:
    from .tasks import scan_file

    file = _own_pending(actor, file_id)
    if file.status != File.Status.AWAITING_UPLOAD:
        raise Problem("state.invalid_transition", "This upload was already completed.")
    head = storage.head(file.storage_key)
    if head is None:
        raise Problem("state.invalid_transition", "The file has not been uploaded yet.")
    file.size_bytes = int(head["ContentLength"])
    file.status = File.Status.SCANNING
    file.save(update_fields=["size_bytes", "status"])
    audit.record("file.uploaded", "file", file.id, {"size": file.size_bytes}, actor_id=actor.identity_id)
    organization_id = str(actor.organization_id)
    transaction.on_commit(lambda: scan_file.delay(str(file.id), organization_id=organization_id))
    return file


def run_scan(file_id: uuid.UUID) -> File | None:
    """Worker side; idempotent: only a file still in `scanning` is processed."""
    file = File.objects.select_for_update().filter(id=file_id).first()
    if file is None or file.status != File.Status.SCANNING:
        return file
    data = storage.read(file.storage_key, file.max_bytes)
    verdict = inspect(data, file.original_name, file.declared_type, limits(file.max_bytes))
    file.sha256 = hashlib.sha256(data).hexdigest()
    file.size_bytes = len(data)
    file.detected_type = verdict.detected_type
    if not verdict.ok:
        file.status, file.reason = File.Status.REJECTED, verdict.reason
    else:
        result = scan(data)  # raises ScannerUnavailable -> task retry; the file stays in `scanning`
        if result.clean:
            file.status, file.reason = File.Status.AVAILABLE, ""
        else:
            file.status, file.reason = File.Status.QUARANTINED, "files.malware"
            audit.record("file.quarantined", "file", file.id, {"signature": result.signature})
    file.scanned_at = clock.now()
    file.save(update_fields=["sha256", "size_bytes", "detected_type", "status", "reason", "scanned_at"])
    outbox.emit(
        "files.file_scanned",
        {
            "file_id": str(file.id),
            "status": file.status,
            "reason": file.reason,
            "uploaded_by": str(file.uploaded_by_id),
            "name": file.original_name,
        },
    )
    return file


def readable(actor: Actor, file_id: uuid.UUID) -> File:
    file = File.objects.filter(id=file_id).first()
    policy = policy_for(file.context) if file else None
    if file is None or policy is None or not policy.can_read(actor, file):
        raise Problem("not_found")  # existence is not disclosed
    return file


def download_url(actor: Actor, file_id: uuid.UUID) -> str:
    return _url(actor, readable(actor, file_id))


def content(actor: Actor, file_id: uuid.UUID, limit: int, *, purpose: str) -> tuple[bytes, str]:
    """A file the actor may read, as bytes with its detected type, for a server-side purpose such as reading a receipt.
    Only a clean file, and at most `limit` bytes: a larger one is refused. Audited like a download."""
    file = readable(actor, file_id)
    if file.status in (File.Status.AWAITING_UPLOAD, File.Status.SCANNING):
        raise Problem("state.invalid_transition", "The file is still being checked. Try again in a moment.")
    if file.status != File.Status.AVAILABLE:
        raise Problem("state.invalid_transition", "This file is not available.")
    data = storage.read(file.storage_key, limit)
    if len(data) > limit:
        raise Problem("validation.invalid", errors=[{"field": "file_id", "code": "too_large"}])
    audit.record("file.read", "file", file.id, {"purpose": purpose}, actor_id=actor.identity_id)
    return data, file.detected_type


def published_url(actor: Actor, file_id: uuid.UUID, *, quiet: bool = False) -> str:
    """For a record its owner published to the actor (the client portal): the caller has checked that. `quiet` is for
    decoration such as a logo, which nobody audits."""
    return _url(actor, File.objects.get(id=file_id), quiet=quiet)


def _url(actor: Actor, file: File, *, quiet: bool = False) -> str:
    if file.status != File.Status.AVAILABLE:
        raise Problem("state.invalid_transition", "This file is not available.")
    served_type = file.detected_type if file.detected_type in TRUSTED_RENDER_TYPES else "application/octet-stream"
    if not quiet:
        audit.record("file.downloaded", "file", file.id, {}, actor_id=actor.identity_id)
    return storage.presigned_download(
        file.storage_key, file.original_name, served_type, settings.NS_FILE_DOWNLOAD_SECONDS
    )


def described(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """Names and types of files."""
    rows = File.objects.filter(id__in=list(ids)).values_list("id", "original_name", "detected_type")
    return {i: (name, kind) for i, name, kind in rows}


def stored_bytes() -> int:
    """Bytes of the organization's files kept (FR-TEN-03 storage), uploads waiting included at their declared size."""
    from django.db.models import Sum
    from django.db.models.functions import Coalesce

    return int(File.objects.aggregate(n=Sum(Coalesce("size_bytes", "max_bytes")))["n"] or 0)


# The organization's export (S1.12 part 2; FR-TEN-05): the file contents it copies and the archive it keeps.

EXPORT_TYPE = "application/zip"


@dataclass(frozen=True)
class StoredFile:
    id: uuid.UUID
    name: str
    size: int


def available_files() -> list[StoredFile]:
    """Files whose scan passed. Quarantined, rejected and unfinished uploads have no content to hand over."""
    rows = File.objects.filter(status=File.Status.AVAILABLE).order_by("id")
    return [StoredFile(f.id, f.original_name, int(f.size_bytes or 0)) for f in rows]


def file_chunks(file_id: uuid.UUID, chunk: int = 1024 * 1024) -> Iterator[bytes] | None:
    """The file's content in chunks, or None when storage no longer holds it."""
    body = storage.stream(File.objects.get(id=file_id).storage_key)
    if body is None:
        return None

    def chunks() -> Iterator[bytes]:
        try:
            yield from body.iter_chunks(chunk)
        finally:
            body.close()

    return chunks()


def export_key(organization_id: uuid.UUID, export_id: uuid.UUID) -> str:
    return f"org/{organization_id}/exports/{export_id}.zip"


def keep_export(key: str, path: str) -> None:
    storage.upload(key, path, EXPORT_TYPE)


def export_url(key: str, filename: str) -> str:
    """A signed link valid for minutes (ADR-0009), always an attachment."""
    return storage.presigned_download(key, filename, EXPORT_TYPE, settings.NS_FILE_DOWNLOAD_SECONDS)


def drop_export(key: str) -> None:
    storage.delete(key)
