"""Files API (API_SPECIFICATION §5: Files)."""

import uuid
from datetime import datetime

from django.http import HttpRequest, HttpResponseRedirect
from ninja import Router, Schema, Status

from contexts.iam import policy

from . import services
from .models import File

router = Router(tags=["files"])


class IntentIn(Schema):
    name: str
    content_type: str
    size: int
    context: str = "personal"


class UploadTarget(Schema):
    url: str
    fields: dict[str, str]


class IntentOut(Schema):
    file_id: uuid.UUID
    upload: UploadTarget


class FileOut(Schema):
    id: uuid.UUID
    name: str
    content_type: str
    size: int | None
    status: str
    reason: str
    created_at: datetime


def _out(file: File) -> FileOut:
    return FileOut(
        id=file.id,
        name=file.original_name,
        content_type=file.detected_type or file.declared_type,
        size=file.size_bytes,
        status=file.status,
        reason=file.reason,
        created_at=file.created_at,
    )


@router.post("/files/upload-intents", response={201: IntentOut})
@policy.member()
def create_upload_intent(request: HttpRequest, payload: IntentIn) -> Status[IntentOut]:
    intent = services.create_intent(
        policy.current_actor(request), payload.name, payload.content_type, payload.size, payload.context
    )
    return Status(201, IntentOut(file_id=intent.file.id, upload=UploadTarget(url=intent.url, fields=intent.fields)))


@router.post("/files/{file_id}/complete", response={202: FileOut})
@policy.member()
def complete_upload(request: HttpRequest, file_id: uuid.UUID) -> Status[FileOut]:
    return Status(202, _out(services.complete(policy.current_actor(request), file_id)))


@router.get("/files/{file_id}", response=FileOut)
@policy.member()
def get_file(request: HttpRequest, file_id: uuid.UUID) -> FileOut:
    return _out(services.readable(policy.current_actor(request), file_id))


@router.get("/files/{file_id}/download", response={302: None})
@policy.member()
def download_file(request: HttpRequest, file_id: uuid.UUID) -> HttpResponseRedirect:
    response = HttpResponseRedirect(services.download_url(policy.current_actor(request), file_id))
    response["Cache-Control"] = "no-store"
    return response
