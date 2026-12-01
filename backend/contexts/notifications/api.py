"""Notifications API (API_SPECIFICATION §5): the reader's own notifications only."""

import uuid
from datetime import datetime
from typing import Any

from django.http import HttpRequest
from ninja import Field, Router, Schema, Status

from contexts.iam import policy
from kernel import clock
from kernel.pagination import DEFAULT_LIMIT, InvalidCursor, keyset_page
from kernel.problems import Problem

from .models import Notification

router = Router(tags=["notifications"])


class NotificationOut(Schema):
    id: uuid.UUID
    kind: str
    params: dict[str, Any]
    link: str
    created_at: datetime
    read: bool


class NotificationPage(Schema):
    items: list[NotificationOut]
    next_cursor: str | None
    unread: int


class ReadIn(Schema):
    ids: list[uuid.UUID] = Field(default_factory=list)
    all: bool = False


@router.get("/notifications", response=NotificationPage)
@policy.member()
def list_notifications(
    request: HttpRequest, cursor: str | None = None, limit: int = DEFAULT_LIMIT, unread_only: bool = False
) -> NotificationPage:
    actor = policy.current_actor(request)
    mine = Notification.objects.filter(recipient_id=actor.membership_id)
    queryset = mine.filter(read_at__isnull=True) if unread_only else mine
    try:
        page = keyset_page(queryset, cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc
    return NotificationPage(
        items=[
            NotificationOut(
                id=n.id, kind=n.kind, params=n.params, link=n.link, created_at=n.created_at, read=bool(n.read_at)
            )
            for n in page.items
        ],
        next_cursor=page.next_cursor,
        unread=mine.filter(read_at__isnull=True).count(),
    )


@router.post("/notifications/read", response={204: None})
@policy.member()
def mark_read(request: HttpRequest, payload: ReadIn) -> Status[None]:
    actor = policy.current_actor(request)
    mine = Notification.objects.filter(recipient_id=actor.membership_id, read_at__isnull=True)
    (mine if payload.all else mine.filter(id__in=payload.ids)).update(read_at=clock.now())
    return Status(204, None)
