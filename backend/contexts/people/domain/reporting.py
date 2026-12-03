"""Reporting lines (FR-PPL-01): a manager chain may not loop back to the person."""

import uuid
from collections.abc import Mapping

MAX_CHAIN = 64


class ReportingError(ValueError):
    """The message is the error code."""


def check_manager(person: uuid.UUID, manager: uuid.UUID | None, managers: Mapping[uuid.UUID, uuid.UUID | None]) -> None:
    """`managers` maps each person to their current manager. Refuses self-management and any cycle."""
    if manager is None:
        return
    if manager == person:
        raise ReportingError("manager_is_self")
    seen = {person}
    current: uuid.UUID | None = manager
    for _ in range(MAX_CHAIN):
        if current is None:
            return
        if current in seen:
            raise ReportingError("reporting_cycle")
        seen.add(current)
        current = managers.get(current)
    raise ReportingError("reporting_cycle")
