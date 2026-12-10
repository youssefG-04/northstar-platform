"""Entitlements at the API (FR-TEN-03; API_SPECIFICATION §4 "entitlement.*").

The kernel holds only the questions: is a feature in the organization's plan, and is there room for more of something
it limits (seats, storage). The subscription context answers them; it registers itself when the app starts, so any
context can ask without depending on it. With nothing registered (the kernel's own tests), everything is allowed.
A feature outside the plan is refused with `entitlement.not_in_plan`, never with partial data.
"""

from typing import Protocol

from .problems import Problem


class Provider(Protocol):
    def features(self) -> list[str]: ...

    def has(self, feature: str) -> bool: ...

    def room(self, limit: str, adding: int) -> bool: ...


_provider: Provider | None = None


def register(provider: Provider) -> None:
    global _provider
    _provider = provider


def features() -> list[str]:
    """The optional features the organization's plan includes (for /me, so screens hide the others)."""
    return [] if _provider is None else _provider.features()


def has(feature: str) -> bool:
    return _provider is None or _provider.has(feature)


def require(feature: str) -> None:
    if not has(feature):
        raise Problem("entitlement.not_in_plan")


def require_room(limit: str, adding: int = 1) -> None:
    """There is room for `adding` more of what the plan limits (for "storage", bytes); otherwise limit_reached."""
    if _provider is not None and not _provider.room(limit, adding):
        raise Problem("entitlement.limit_reached", errors=[{"field": limit, "code": "entitlement.limit_reached"}])
