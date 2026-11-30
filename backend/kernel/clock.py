"""Injectable clock (BACKEND_ARCHITECTURE §9): date-dependent rules never call datetime.now() directly."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class FrozenClock:
    def __init__(self, at: datetime) -> None:
        if at.tzinfo is None:
            raise ValueError("FrozenClock requires a timezone-aware datetime")
        self._at = at

    def now(self) -> datetime:
        return self._at

    def advance(self, delta: timedelta) -> None:
        self._at = self._at + delta


_SYSTEM_CLOCK = SystemClock()
_clock: ContextVar[Clock | None] = ContextVar("northstar_clock", default=None)


def get_clock() -> Clock:
    return _clock.get() or _SYSTEM_CLOCK


def now() -> datetime:
    return get_clock().now()


@contextmanager
def use_clock(clock: Clock) -> Iterator[Clock]:
    token = _clock.set(clock)
    try:
        yield clock
    finally:
        _clock.reset(token)
