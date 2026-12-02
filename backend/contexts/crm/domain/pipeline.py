"""Leads, opportunities and pipelines: pure rules (FR-CRM-02, FR-CRM-03; rules L-3, L-4, L-5)."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from .normalize import normalize_email, normalize_phone, search_key
from .records import FieldError

OUTCOMES = ("open", "won", "lost")
LEAD_STATUSES = ("new", "contacted", "qualified", "disqualified", "converted")
PRIORITIES = ("", "low", "medium", "high")
CURRENCY = re.compile(r"^[A-Z]{3}$")
MAX_MINOR = 10**15  # 10 trillion in major units: far above any agency deal, well inside BIGINT
# L-5: what a converted opportunity keeps as recorded history.
FROZEN_FIELDS = ("company_id", "stage_id", "value_minor", "currency")
# Lead lifecycle: converted is final; disqualified leads can be reopened.
LEAD_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "new": ("contacted", "qualified", "disqualified"),
    "contacted": ("new", "qualified", "disqualified"),
    "qualified": ("contacted", "disqualified"),
    "disqualified": ("new", "contacted"),
    "converted": (),
}


class RuleError(ValueError):
    """A state rule refused the change; the message is the error code."""


@dataclass(frozen=True)
class StageSpec:
    name_en: str
    name_ar: str
    probability: int
    outcome: str


def check_stages(stages: Sequence[StageSpec]) -> list[FieldError]:
    """A usable pipeline has at least one open, one won and one lost stage; probabilities are 0-100 and follow the
    outcome (won 100, lost 0)."""
    errors = []
    for i, s in enumerate(stages):
        if not (s.name_en.strip() or s.name_ar.strip()):
            errors.append(FieldError(f"stages[{i}].name_en", "name_required"))
        if s.outcome not in OUTCOMES:
            errors.append(FieldError(f"stages[{i}].outcome", "invalid_choice"))
        if not 0 <= s.probability <= 100:
            errors.append(FieldError(f"stages[{i}].probability", "invalid"))
        elif (s.outcome == "won" and s.probability != 100) or (s.outcome == "lost" and s.probability != 0):
            errors.append(FieldError(f"stages[{i}].probability", "outcome_mismatch"))
    outcomes = {s.outcome for s in stages}
    if not {"open", "won", "lost"} <= outcomes:
        errors.append(FieldError("stages", "needs_open_won_lost"))
    return errors


def _text(raw: Mapping[str, object], name: str, errors: list[FieldError], limit: int = 200) -> str:
    value = raw.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        errors.append(FieldError(name, "invalid"))
        return ""
    value = value.strip() if name == "notes" else " ".join(value.split())
    if len(value) > limit:
        errors.append(FieldError(name, "too_long"))
    return value


def _money(raw: Mapping[str, object], errors: list[FieldError]) -> tuple[int, str]:
    amount = raw.get("value_minor", 0) or 0
    currency = str(raw.get("currency") or "").strip().upper()
    if isinstance(amount, bool) or not isinstance(amount, int) or not 0 <= amount <= MAX_MINOR:
        errors.append(FieldError("value_minor", "invalid"))
        amount = 0
    if not CURRENCY.match(currency):
        errors.append(FieldError("currency", "invalid_currency"))
    return amount, currency


def _date(raw: Mapping[str, object], name: str, errors: list[FieldError]) -> date | None:
    value = raw.get(name)
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        errors.append(FieldError(name, "invalid_date"))
        return None


def _list(raw: Mapping[str, object], name: str, errors: list[FieldError]) -> list[str]:
    value = raw.get(name) or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value) or len(value) > 20:
        errors.append(FieldError(name, "invalid"))
        return []
    return [" ".join(v.split())[:120] for v in value if v.strip()]


@dataclass(frozen=True)
class LeadData:
    name: str
    company_name: str
    contact_name: str
    email: str
    phone: str
    phone_key: str
    industry: str
    priority: str
    value_minor: int
    currency: str
    interested_services: list[str]
    next_followup: date | None
    notes: str
    search_text: str

    def duplicate_keys(self) -> dict[str, tuple[str, str]]:
        keys = {"email": ("email", self.email), "phone": ("phone_key", self.phone_key)}
        return {f: kv for f, kv in keys.items() if kv[1]}


def clean_lead(raw: Mapping[str, object]) -> tuple[LeadData | None, list[FieldError]]:
    errors: list[FieldError] = []
    name = _text(raw, "name", errors)
    if not name:
        errors.append(FieldError("name", "required"))
    company_name, contact_name = _text(raw, "company_name", errors), _text(raw, "contact_name", errors)
    industry = _text(raw, "industry", errors, 100)
    priority = _text(raw, "priority", errors, 10)
    if priority not in PRIORITIES:
        errors.append(FieldError("priority", "invalid_choice"))
    email_text, phone = _text(raw, "email", errors, 254), _text(raw, "phone", errors, 40)
    email = phone_key = ""
    try:
        email = normalize_email(email_text) if email_text else ""
    except ValueError as exc:
        errors.append(FieldError("email", str(exc)))
    try:
        phone_key = normalize_phone(phone) if phone else ""
    except ValueError as exc:
        errors.append(FieldError("phone", str(exc)))
    value_minor, currency = _money(raw, errors)
    services = _list(raw, "interested_services", errors)
    followup = _date(raw, "next_followup", errors)
    notes = _text(raw, "notes", errors, 5000)
    if errors:
        return None, errors
    search = " ".join(p for p in (search_key(x) for x in (name, company_name, contact_name, email, phone_key)) if p)
    return LeadData(
        name, company_name, contact_name, email, phone, phone_key, industry, priority, value_minor, currency,
        services, followup, notes, search,
    ), []  # fmt: skip


@dataclass(frozen=True)
class OpportunityData:
    name: str
    value_minor: int
    currency: str
    expected_close: date | None
    services: list[str] = field(default_factory=list)
    competitors: str = ""
    notes: str = ""
    search_text: str = ""


def clean_opportunity(raw: Mapping[str, object]) -> tuple[OpportunityData | None, list[FieldError]]:
    errors: list[FieldError] = []
    name = _text(raw, "name", errors)
    if not name:
        errors.append(FieldError("name", "required"))
    value_minor, currency = _money(raw, errors)
    expected_close = _date(raw, "expected_close", errors)
    services = _list(raw, "services", errors)
    competitors, notes = _text(raw, "competitors", errors, 500), _text(raw, "notes", errors, 5000)
    if errors:
        return None, errors
    return OpportunityData(
        name, value_minor, currency, expected_close, services, competitors, notes, search_key(name)
    ), []


def check_close(outcome: str, *, confirmed: bool, lost_reason: str) -> None:
    """L-4: moving to a Won or Lost stage needs explicit confirmation; Lost also needs a reason."""
    if outcome == "open":
        return
    if not confirmed:
        raise RuleError("confirmation_required")
    if outcome == "lost" and not lost_reason.strip():
        raise RuleError("lost_reason_required")


def check_frozen(changes: Mapping[str, object], current: Mapping[str, object]) -> None:
    """L-5: a converted opportunity keeps its company, stage, value and currency."""
    if any(k in changes and changes[k] != current.get(k) for k in FROZEN_FIELDS):
        raise RuleError("frozen")


def check_lead_status(current: str, new: str) -> None:
    if new == current:
        return
    if new not in LEAD_STATUSES or new not in LEAD_TRANSITIONS[current]:
        raise RuleError("invalid_transition")
