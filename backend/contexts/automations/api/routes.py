"""Automations API (S1.11 part 4; FR-AUT-01; screen S-74): the built-in automations and turning each off or on.
Both need `org.settings:manage`; the automations themselves run daily and only notify."""

from dataclasses import asdict
from typing import Any, Literal

from django.http import HttpRequest
from ninja import Router, Schema

from contexts.iam import policy

from ..application import automations

router = Router(tags=["automations"])
SETTINGS = "org.settings:manage"
Key = Literal[
    "deadline_risk", "timesheet_reminders", "budget_thresholds", "overdue_invoices", "renewal_reminders",
    "stale_deals",
]  # fmt: skip


class AutomationOut(Schema):
    key: Key
    enabled: bool
    changed_by: str
    changed_at: str


class AutomationIn(Schema):
    enabled: bool


@router.get("/automations", response=list[AutomationOut])
@policy.permission(SETTINGS)
def list_automations(request: HttpRequest) -> Any:
    return [asdict(a) for a in automations.automations()]


@router.put("/automations/{key}", response=AutomationOut)
@policy.permission(SETTINGS)
def switch_automation(request: HttpRequest, key: Key, payload: AutomationIn) -> Any:
    return asdict(automations.switch(policy.current_actor(request), key, payload.enabled))
