"""Retention (AI_GOVERNANCE §6): conversations are deleted after twelve months untouched."""

from datetime import date

from kernel.schedule import daily

from .application.assistant import purge


@daily("ai.retention")
def retention(day: date) -> int:
    return purge(day)
