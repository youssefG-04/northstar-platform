"""Keyset pagination (spike rule R-5): ORDER BY id DESC with an opaque cursor, never OFFSET.

Constant query count per page, stable under concurrent inserts, and the tenant-leading
UNIQUE (organization_id, id) index serves the scan.
"""

import base64
import binascii
import uuid
from dataclasses import dataclass

from django.db import models

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


class InvalidCursor(ValueError):
    pass


@dataclass(frozen=True)
class Page[M: models.Model]:
    items: list[M]
    next_cursor: str | None


def encode_cursor(last_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(last_id.bytes).rstrip(b"=").decode()


def decode_cursor(cursor: str) -> uuid.UUID:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        return uuid.UUID(bytes=raw)
    except (binascii.Error, ValueError) as exc:
        raise InvalidCursor("invalid cursor") from exc


def keyset_page[M: models.Model](
    queryset: "models.QuerySet[M]", *, cursor: str | None, limit: int = DEFAULT_LIMIT
) -> Page[M]:
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    queryset = queryset.order_by("-id")
    if cursor:
        queryset = queryset.filter(id__lt=decode_cursor(cursor))
    rows = list(queryset[: limit + 1])
    next_cursor = encode_cursor(rows[limit - 1].pk) if len(rows) > limit else None
    return Page(rows[:limit], next_cursor)
