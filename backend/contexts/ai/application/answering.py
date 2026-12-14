"""How many questions one organization may have answered at once (ST-DOS-02; S1.13 part 3c).

A question, and a receipt reading, holds one of the API's threads for as long as the model works on it: seconds, up
to minutes. The monthly cap bounds how many questions a month, not how many at once, so without this one
organization's people could hold every thread of the cell. Each organization has NS_AI_AT_ONCE slots, kept in Valkey;
a question asked while they are all taken is answered at once with 429 `ai.busy`, and nothing is saved or counted.

A slot is freed when its question ends, and expires on its own if the process holding it dies. When Valkey cannot be
reached questions go through, as with the rate limits: a limit protects the service and never takes it down.
"""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from django.conf import settings
from django.core.cache import cache

from kernel.problems import Problem
from kernel.tenancy import require_organization_id

from ..domain import loop

log = logging.getLogger(__name__)
OPEN = "open"  # Valkey could not be reached: no slot is held


def slot_key(organization_id: uuid.UUID, n: int) -> str:
    return f"ns:{organization_id}:ai:answering:{n}"


def _hold_seconds() -> int:
    """The longest a question can run: every round's model call timing out, and a minute more."""
    return int((loop.MAX_ROUNDS + 1) * settings.NS_AI_TIMEOUT_SECONDS) + 60


def _take(organization_id: uuid.UUID, token: str) -> str | None:
    for n in range(settings.NS_AI_AT_ONCE):
        key = slot_key(organization_id, n)
        if cache.add(key, token, _hold_seconds()):
            return key
    return None


@contextmanager
def slot() -> Iterator[None]:
    """Hold one of the organization's slots while the model answers; `ai.busy` when none is free."""
    organization_id = require_organization_id()
    token = uuid.uuid4().hex
    try:
        held = _take(organization_id, token)
    except Exception:
        log.warning("AI slots unavailable", exc_info=True)
        held = OPEN
    if held is None:
        raise Problem("ai.busy")
    try:
        yield
    finally:
        if held != OPEN:
            try:
                if cache.get(held) == token:
                    cache.delete(held)
            except Exception:
                log.warning("AI slot not freed; it expires on its own", exc_info=True)
