"""The organization's export (S1.12 part 2; FR-TEN-05, N-20; API_SPECIFICATION: POST /organization/export -> job).

Only the Owner holds `data.export_org:manage`. Asking for an export and downloading one both need a sign-in in the
last few minutes (step-up, N-23), because the archive holds everything the organization has."""

import uuid
from datetime import datetime
from typing import Any, Literal

from django.http import HttpRequest
from ninja import Router, Schema
from ninja.responses import Status

from contexts.iam import policy

from ..application import exports

router = Router(tags=["lifecycle"])
EXPORT = "data.export_org:manage"


class ExportCounts(Schema):
    tables: int = 0
    rows: int = 0
    files: int = 0
    missing_files: int = 0
    people: int = 0


class ExportOut(Schema):
    id: str
    status: Literal["queued", "running", "ready", "failed", "expired"]
    requested_at: datetime
    finished_at: datetime | None
    expires_at: datetime | None
    size_bytes: int | None
    sha256: str
    counts: ExportCounts


class LinkOut(Schema):
    url: str


def shown(export: Any) -> dict[str, Any]:
    return {
        "id": str(export.id),
        "status": export.status,
        "requested_at": export.requested_at,
        "finished_at": export.finished_at,
        "expires_at": export.expires_at,
        "size_bytes": export.size_bytes,
        "sha256": export.sha256,
        "counts": export.counts or {},
    }


@router.get("/organization/exports", response=list[ExportOut])
@policy.permission(EXPORT)
def list_exports(request: HttpRequest) -> Any:
    return [shown(e) for e in exports.recent()]


@router.post("/organization/export", response={202: ExportOut})
@policy.permission(EXPORT, step_up=True)
def request_export(request: HttpRequest) -> Status[Any]:
    return Status(202, shown(exports.request(policy.current_actor(request))))


@router.post("/organization/exports/{export_id}/download", response=LinkOut)
@policy.permission(EXPORT, step_up=True)
def download_export(request: HttpRequest, export_id: uuid.UUID) -> Any:
    return {"url": exports.download(policy.current_actor(request), export_id)}
