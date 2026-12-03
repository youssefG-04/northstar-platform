"""Compensation (`COMP`; user decision S1.1): effective-dated pay history, append-only. Reading needs the
people.compensation permission over the person AND the `COMP` class; every read is audited. Costing never uses it."""

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from django.db import IntegrityError, transaction

from contexts.iam import directory
from contexts.iam.policy import Actor, can
from kernel import audit
from kernel.problems import Problem

from ..infrastructure.models import PAY_PERIODS, Compensation, EmployeeProfile
from ..policies import COMP_MANAGE, COMP_READ
from .profiles import _profile
from .taxonomy import invalid

CURRENCY = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class PayView:
    id: uuid.UUID
    amount_minor: int
    currency: str
    period: str
    effective_from: date
    reason: str
    recorded_by: str
    created_at: datetime


def _allowed(actor: Actor, permission: str, profile: EmployeeProfile) -> None:
    if "COMP" not in actor.classes:
        raise Problem("policy.class_required")
    # Scope over the person, through their profile (the same O/T/D rules as the compensation rows).
    if not can(actor, permission, profile):
        raise Problem("policy.forbidden")


def history(actor: Actor, membership_id: uuid.UUID) -> list[PayView]:
    profile = _profile(actor, membership_id)
    _allowed(actor, COMP_READ, profile)
    rows = list(Compensation.objects.filter(membership_id=membership_id).order_by("-effective_from"))
    people = directory.members([r.recorded_by_id for r in rows])
    audit.record("people.compensation.viewed", "employee_profile", profile.id, {"entries": len(rows)},
                 actor_id=actor.identity_id)  # fmt: skip
    return [
        PayView(r.id, r.amount_minor, r.currency, r.period, r.effective_from, r.reason,
                people[r.recorded_by_id].name if r.recorded_by_id in people else "", r.created_at)
        for r in rows
    ]  # fmt: skip


def record(actor: Actor, membership_id: uuid.UUID, data: Mapping[str, Any]) -> list[PayView]:
    """A new dated entry; earlier entries are never changed (a correction is a new entry with a reason)."""
    profile = _profile(actor, membership_id)
    _allowed(actor, COMP_MANAGE, profile)
    if membership_id == actor.membership_id:
        raise Problem("policy.sod_violation", "You cannot set your own pay.", extra={"rule": "SOD-1"})
    errors = []
    currency = str(data.get("currency") or "").upper()
    if not CURRENCY.match(currency):
        errors.append(("currency", "invalid_currency"))
    if data.get("period") not in PAY_PERIODS:
        errors.append(("period", "invalid_choice"))
    try:
        amount = int(data["amount_minor"])
        if amount < 0:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        errors.append(("amount_minor", "invalid_amount"))
        amount = 0
    try:
        effective = date.fromisoformat(str(data["effective_from"]))
    except (KeyError, ValueError):
        errors.append(("effective_from", "invalid_date"))
        effective = date.min
    if errors:
        raise invalid(*errors)
    row = Compensation(membership_id=membership_id, amount_minor=amount, currency=currency, period=data["period"],
                       effective_from=effective, reason=str(data.get("reason") or "").strip()[:300],
                       recorded_by_id=actor.membership_id)  # fmt: skip
    try:
        with transaction.atomic():
            row.save(force_insert=True)
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "effective_from", "code": "duplicate"}]) from None
    # The amount stays out of the audit log; the entry id and date identify it for reviewers with COMP.
    audit.record("people.compensation.recorded", "employee_profile", profile.id,
                 {"entry_id": str(row.id), "effective_from": effective.isoformat()},
                 actor_id=actor.identity_id)  # fmt: skip
    return history(actor, membership_id)
