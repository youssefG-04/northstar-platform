"""Idempotency keys for mutating requests (API_DESIGN; DoD-3).

Call inside the request's tenant transaction. The first request inserts the key, runs the work and stores the
response in the same transaction. A concurrent duplicate blocks on the unique index until the first commits, then
replays the stored response. Reusing a key with a different request body is rejected.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError, transaction

from .models import IdempotencyKey


class IdempotencyConflict(Exception):
    """The key was already used for a different request."""


@dataclass(frozen=True)
class IdempotentResult:
    status_code: int
    body: Any
    replayed: bool


def fingerprint(body: Any) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def run_idempotent(key: str, endpoint: str, body: Any, work: Callable[[], tuple[int, Any]]) -> IdempotentResult:
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("run_idempotent must run inside the tenant transaction")
    digest = fingerprint(body)
    try:
        with transaction.atomic():
            record = IdempotencyKey.objects.create(key=key, endpoint=endpoint, fingerprint=digest)
    except IntegrityError:
        existing = IdempotencyKey.objects.get(key=key, endpoint=endpoint)
        if existing.fingerprint != digest:
            raise IdempotencyConflict(key) from None
        return IdempotentResult(existing.status_code or 0, existing.response, replayed=True)
    status_code, response = work()
    record.status_code, record.response = status_code, response
    record.save(update_fields=["status_code", "response"])
    return IdempotentResult(status_code, response, replayed=False)
