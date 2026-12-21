"""How many questions one organization may have answered at once (ST-DOS-02; S1.13 part 3c).

A question is answered by a worker on the `ai` queue, and a receipt reading by the API, each for as long as the model
works on it: seconds, up to minutes. The monthly cap bounds how many questions a month, not how many at once, so
without this one organization's people could hold every worker (or thread) of the cell. Each organization has
NS_AI_AT_ONCE slots, kept in Valkey. A question asked while they are all taken is refused at once with 429 `ai.busy`
(`has_room`), and nothing is saved or counted; the worker holds a slot while the model answers (`slot`).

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


def hold_seconds() -> int:
    """The longest a question can run: every round's model call timing out, and a minute more."""
    return int((loop.MAX_ROUNDS + 1) * settings.NS_AI_TIMEOUT_SECONDS) + 60


def _take(organization_id: uuid.UUID, token: str) -> str | None:
    for n in range(settings.NS_AI_AT_ONCE):
        key = slot_key(organization_id, n)
        if cache.add(key, token, hold_seconds()):
            return key
    return None


def has_room(organization_id: uuid.UUID) -> bool:
    """Whether one of the organization's slots is free now (asked before a question is saved). Open when Valkey is
    down, as `slot` is."""
    try:
        taken = cache.get_many([slot_key(organization_id, n) for n in range(settings.NS_AI_AT_ONCE)])
    except Exception:
        log.warning("AI slots unavailable", exc_info=True)
        return True
    return len(taken) < settings.NS_AI_AT_ONCE


@contextmanager
def slot(organization_id: uuid.UUID | None = None) -> Iterator[None]:
    """Hold one of the organization's slots while the model answers; `ai.busy` when none is free. A worker names the
    organization: it holds the slot outside any transaction, so there is no tenant context to read it from."""
    organization_id = organization_id or require_organization_id()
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
