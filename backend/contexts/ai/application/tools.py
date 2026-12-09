"""The assistant's tools (FR-AI-01; ADR-0015 §2, ADR-0045).

Each tool is one query of another context's application layer, called as the person asking, so it returns exactly
what the person could open in the app, and no more. A tool needs the permission its page needs; a person without it
is never offered the tool, and a call to it is refused. Results are minimized to what an answer needs and written in
the units people read: money in currency units ("1234.50"), time in hours, shares in percent. Unknown figures are
null with their reasons, never zero (L-15, N-17); restricted figures say so.

Write tools (S1.11 part 2; module `actions`) never change anything when the model calls them. They run the change in
a savepoint that is rolled back (the dry run), and what it would do becomes a proposal: the person who asked confirms
it within 24 hours, and only then it runs, with their rights (module `proposals`). Tools that would decide pay,
evaluations, hiring, invoices or payments are never registered (SOD-6, AI_GOVERNANCE §4).
"""

import calendar
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction

from contexts.analytics.application import home as homes
from contexts.analytics.application import reports
from contexts.analytics.domain.figures import Figure
from contexts.approvals.application import engine as approvals
from contexts.billing.application import invoices as billing_invoices
from contexts.billing.application import payments as billing
from contexts.crm.application import companies as crm_companies
from contexts.crm.application import opportunities as crm_opportunities
from contexts.delivery.application import projects as delivery_projects
from contexts.delivery.application import tasks as delivery_tasks
from contexts.iam.policy import Actor
from contexts.resourcing.application import bookings as resourcing
from kernel import clock
from kernel.problems import Problem

from ..domain.loop import ToolResult
from ..domain.messages import ToolCall, ToolSpec
from ..domain.safety import sanitize

log = logging.getLogger(__name__)

# What no registry may ever hold (SOD-6; AI_GOVERNANCE §4): registering one of these fails at import.
FORBIDDEN = frozenset(
    {
        "publish_evaluation",
        "approve_evaluation",
        "score_evaluation",
        "decide_appeal",
        "approve_payroll",
        "hire_candidate",
        "terminate_employee",
        "issue_invoice",
        "approve_invoice",
        "record_payment",
        "credit_invoice",
        "grant_role",
        "run_sql",
        "delete_record",
    }
)
# The permission each tool's page needs (the API routes of the same queries).
COST_READ = "finance.cost:read"
PAYMENTS_READ = "finance.payments:read"
INVOICES_READ = "finance.invoices:read"
TASK_READERS = ("delivery.tasks:read", "delivery.tasks:work", "delivery.tasks:assign")
COMPANIES_READ = "crm.companies:read"
PIPELINE_READ = "crm.pipeline:read"
SCHEDULE_READ = "resourcing.schedule:read"
PROJECTS_READ = "delivery.projects:read"
MONTH = re.compile(r"^(\d{4}-(0[1-9]|1[0-2]))?$")
ID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
ID_OR_EMPTY = r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?$"
DAY_OR_EMPTY = r"^(\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01]))?$"
PREPARED = (
    "Prepared, not done: nothing has changed. The person sees this proposal under your answer and confirms or "
    "dismisses it there. Tell them what it would change; never say it is done."
)
_CENT = Decimal("0.01")


Shown = tuple[str, str]  # (kind, value) of a field as a person reads it: kind tells the panel how to show the value


@dataclass(frozen=True)
class Effect:
    """What a write tool did (or, in the dry run, would do): the record's fields after it, and where to see it."""

    subject: str  # the record by name: a task's title, the work of a booking
    fields: dict[str, Shown]
    link: str


@dataclass(frozen=True)
class Draft:
    """A write prepared by the dry run, to be kept as a proposal."""

    tool: str
    subject: str
    arguments: dict[str, Any]
    changes: list[dict[str, str]]  # [{"field", "kind", "before", "after"}]
    lock: int | None


@dataclass(frozen=True)
class Tool:
    """A read tool's handler is `(actor, **arguments)` and returns data. A write tool's handler is
    `(actor, lock, **arguments)`, makes the change through the owning context's service and returns an `Effect`;
    `current`, for changes to an existing record, returns its fields and version before the change."""

    name: str
    description: str
    properties: dict[str, dict[str, Any]]
    handler: Callable[..., Any]
    link: str  # where a person sees the same records in the app
    permissions: tuple[str, ...] = ()  # any one of them; empty: everyone on the staff
    offered: Callable[[Actor], bool] | None = None  # a further condition, e.g. having a home
    defaults: dict[str, Any] = field(default_factory=dict)
    writes: bool = False
    current: Callable[..., tuple[dict[str, Shown], int | None]] | None = None

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": list(self.properties),
                "properties": self.properties,
            },
        )

    def allowed(self, actor: Actor) -> bool:
        if actor.member_type not in ("staff", "contractor"):
            return False
        if self.permissions and not any(actor.scopes(p) for p in self.permissions):
            return False
        return self.offered is None or self.offered(actor)


REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> None:
    if tool.name in FORBIDDEN:
        raise ValueError(f"{tool.name} may never be an AI tool (SOD-6)")
    REGISTRY[tool.name] = tool


def offered(actor: Actor) -> list[Tool]:
    return [t for t in REGISTRY.values() if t.allowed(actor)]


# arguments ------------------------------------------------------------------------------------------------------------


class Invalid(Exception):
    pass


def _validate(tool: Tool, arguments: Mapping[str, Any]) -> dict[str, Any]:
    unknown = set(arguments) - set(tool.properties)
    if unknown:
        raise Invalid(f"unknown arguments: {sorted(unknown)}")
    clean: dict[str, Any] = {}
    for name, schema in tool.properties.items():
        value = arguments.get(name, tool.defaults.get(name, "" if schema["type"] == "string" else 0))
        if schema["type"] == "string":
            if not isinstance(value, str):
                raise Invalid(f"{name} must be text")
            value = value.strip()
            if "enum" in schema and value not in schema["enum"]:
                raise Invalid(f"{name} must be one of {schema['enum']}")
            if len(value) > schema.get("maxLength", 100):
                raise Invalid(f"{name} is too long")
            if "pattern" in schema and not re.match(schema["pattern"], value):
                raise Invalid(f"{name} is not in the expected form")
        else:
            if isinstance(value, bool) or not isinstance(value, int | float) or int(value) != value:
                raise Invalid(f"{name} must be a whole number")
            value = int(value)
            if not schema.get("minimum", 0) <= value <= schema.get("maximum", 10**6):
                raise Invalid(f"{name} is out of range")
        clean[name] = value
    return clean


def execute(actor: Actor, call: ToolCall) -> tuple[ToolResult, str, int]:
    """Run one call as `actor`. Returns the result, its outcome code for the log, and how long it took."""
    started = time.monotonic()

    def done(result: ToolResult, outcome: str) -> tuple[ToolResult, str, int]:
        return result, outcome, int((time.monotonic() - started) * 1000)

    tool = REGISTRY.get(call.name)
    if tool is None:
        return done(ToolResult(ok=False, error="unknown_tool"), "unknown_tool")
    if not tool.allowed(actor):
        return done(ToolResult(ok=False, error="forbidden"), "forbidden")
    try:
        arguments = _validate(tool, call.arguments)
    except Invalid as exc:
        return done(ToolResult(ok=False, error=f"invalid: {exc}"), "invalid")
    if tool.writes:
        return done(*_dry_run(actor, tool, arguments))
    try:
        data = tool.handler(actor, **arguments)
    except Problem as exc:
        code = "forbidden" if exc.status == 403 else "not_found" if exc.status == 404 else "invalid"
        return done(ToolResult(ok=False, error=code), code)
    except Exception:  # never leak internals to the model; nothing was changed, the tools only read
        log.exception("ai tool %s failed", call.name)
        return done(ToolResult(ok=False, error="failed"), "failed")
    flags: list[str] = []
    clean = sanitize(data, flags)
    return done(ToolResult(ok=True, data=clean, flagged=bool(flags)), "ok")


class _Rollback(Exception):
    pass


def refusal(exc: Problem) -> str:
    """Why a write was refused, in words the model can pass on: the problem's kind and the fields at fault."""
    kind = {403: "forbidden", 404: "not_found", 409: "conflict", 412: "conflict", 428: "conflict"}.get(
        exc.status, "invalid"
    )
    fields = ", ".join(f"{e.get('field', '')} {e.get('code', '')}".strip() for e in exc.errors)
    detail = fields or exc.detail
    return f"{kind}: {detail}"[:300] if detail else kind


def _dry_run(actor: Actor, tool: Tool, arguments: dict[str, Any]) -> tuple[ToolResult, str]:
    """Make the change in a savepoint and roll it back: the service's own checks run, and nothing stays."""
    try:
        before, lock = tool.current(actor, **arguments) if tool.current else ({}, None)
        effects: list[Effect] = []
        try:
            with transaction.atomic():
                effects.append(tool.handler(actor, lock, **arguments))
                raise _Rollback
        except _Rollback:
            pass
    except Problem as exc:
        outcome = {403: "forbidden", 404: "not_found"}.get(exc.status, "invalid")
        return ToolResult(ok=False, error=refusal(exc)), outcome
    except Exception:
        log.exception("ai write tool %s failed in its dry run", tool.name)
        return ToolResult(ok=False, error="failed"), "failed"
    effect = effects[0]
    changes = [
        {"field": name, "kind": kind, "before": before[name][1] if name in before else "", "after": value}
        for name, (kind, value) in effect.fields.items()
        if (before[name][1] if name in before else "") != value
    ]
    if not changes:
        return ToolResult(ok=False, error="invalid: nothing would change"), "invalid"
    flags: list[str] = []
    data = sanitize({"proposal": PREPARED, "subject": effect.subject, "changes": changes}, flags)
    draft = Draft(tool.name, effect.subject[:300], arguments, changes, lock)
    return ToolResult(ok=True, data=data, flagged=bool(flags), proposal=draft), "proposed"


# units ----------------------------------------------------------------------------------------------------------------


def amount(minor: int) -> str:
    return str((Decimal(minor) / 100).quantize(_CENT))


def money(minor: int, currency: str) -> dict[str, str]:
    return {"amount": amount(minor), "currency": currency}


def hours(minutes: int) -> str:
    return str((Decimal(minutes) / 60).quantize(_CENT, rounding=ROUND_HALF_UP).normalize())


def percent(bp: int) -> str:
    return str((Decimal(bp) / 100).quantize(_CENT, rounding=ROUND_HALF_UP).normalize())


def figure(f: Figure | None, unit: str) -> dict[str, Any]:
    """A figure as the model reads it: restricted, unavailable with its reasons, or its value."""
    if f is None:
        return {"restricted": True}
    if f.value is None:
        return {"value": None, "unavailable_because": list(f.reasons)}
    value = amount(f.value) if unit == "money" else percent(f.value) if unit == "percent" else str(f.value)
    return {"value": value, "unit": "EGP" if unit == "money" else unit}


def _months(start: str, end: str) -> tuple[str, str]:
    """Empty means this month; one given alone covers that month."""
    first = start or end or clock.now().strftime("%Y-%m")
    return first, end or first


def _dates(start: str, end: str) -> tuple[date, date]:
    """Whole months; empty means this month up to today."""
    if not start and not end:
        today = clock.now().date()
        return today.replace(day=1), today
    first, last = _months(start, end)
    b = date.fromisoformat(last + "-01")
    return date.fromisoformat(first + "-01"), b.replace(day=calendar.monthrange(b.year, b.month)[1])


MONTH_FROM = {"type": "string", "pattern": MONTH.pattern, "description": "First month, YYYY-MM; empty: this month"}
MONTH_TO = {"type": "string", "pattern": MONTH.pattern, "description": "Last month, YYYY-MM; empty: same as from"}


# tools ----------------------------------------------------------------------------------------------------------------


def _home(actor: Actor, view: str, start: str, end: str) -> dict[str, Any]:
    first, last = _months(start, end)
    h = homes.home(actor, view or None, first, last, "previous")  # type: ignore[arg-type]
    out: dict[str, Any] = {
        "home": h.view,
        "homes_available": list(h.views),
        "period": {"from": h.current.start.isoformat(), "to": h.current.end.isoformat()},
        "compared_with": (
            {"from": h.previous.start.isoformat(), "to": h.previous.end.isoformat()} if h.previous else None
        ),
        "figures": [
            {
                "key": t.key,
                "label": t.key.replace("_", " "),
                **figure(t.current, t.unit),
                "as_of_today": t.as_of_today,
                **({"previous": figure(t.previous, t.unit)} if t.previous is not None else {}),
                **({"total_unweighted": figure(t.detail, t.unit)} if t.detail is not None else {}),
            }
            for t in h.tiles
        ],
        "needs_attention": [{"what": a.key.replace("_", " "), "count": a.count} for a in h.attention],
    }
    if h.ranking is not None:
        out["clients_by_margin"] = [
            {
                "client": r.name or r.name_ar,
                "revenue": figure(r.revenue, "money"),
                "margin_percent": figure(r.margin_bp, "percent"),
            }
            for r in h.ranking
        ]
    if h.ageing is not None:
        labels = ("not due yet", "1-30 days late", "31-60 days late", "61-90 days late", "over 90 days late")
        out["receivables_by_lateness"] = [
            {"bucket": label, **figure(f, "money")} for label, f in zip(labels, h.ageing, strict=True)
        ]
    if h.capacity is not None:
        out["capacity_next_weeks"] = [
            {
                "team": row.name or row.name_ar or "No team",
                "people": row.people,
                "weeks": [
                    {
                        "week_of": c.week_start.isoformat(),
                        "capacity_hours": hours(c.capacity_minutes),
                        "confirmed_hours": hours(c.confirmed_minutes),
                        "tentative_hours": hours(c.tentative_minutes),
                    }
                    for c in row.cells
                ],
            }
            for row in h.capacity
        ]
    if h.budgets is not None:
        out["budgets_nearly_used"] = [
            {
                "kind": b.kind,
                "number": b.number,
                "name": b.name,
                "budget_hours": hours(b.budget_minutes),
                "used_hours": hours(b.used_minutes),
                "used_percent": figure(b.burn_bp, "percent"),
            }
            for b in h.budgets
        ]
    if h.stages is not None:
        out["pipeline_by_stage"] = [
            {
                "stage": s.name or s.name_ar,
                "deals": s.count,
                "value": figure(s.value, "money"),
                "weighted": figure(s.weighted, "money"),
            }
            for s in h.stages
        ]
    if h.away is not None:
        out["away_next_two_weeks"] = [
            {
                "person": a.name,
                "leave_type": a.type_name or a.type_name_ar,
                "from": a.start_date.isoformat(),
                "to": a.end_date.isoformat(),
            }
            for a in h.away
        ]
    if h.tasks is not None:
        out["my_open_tasks"] = [
            {
                "id": str(t.id),
                "title": t.title,
                "project": t.project_name,
                "due": t.due_date.isoformat() if t.due_date else None,
                "status": t.status,
                "when": t.when,
                "link": f"/tasks/{t.id}",
            }
            for t in h.tasks
        ]
    if h.leave is not None:
        out["my_leave_left_this_year"] = [
            {
                "leave_type": entry.name or entry.name_ar,
                "days_available": entry.available,
                "days_granted": entry.granted,
            }
            for entry in h.leave
        ]
    return out


def _has_home(actor: Actor) -> bool:
    return bool(homes.views(actor))


register(
    Tool(
        name="home_figures",
        description=(
            "The person's dashboard: headline figures (revenue, margin, cash, receivables, utilization, pipeline, "
            "timesheets, tasks, leave... depending on the home), what needs attention, and the home's lists. "
            "Money figures cover whole months and are compared with the months before; 'as_of_today' figures are not."
        ),
        properties={
            "view": {
                "type": "string",
                "enum": ["", *homes.VIEWS],
                "description": "Which home; empty: the person's own",
            },
            "from": MONTH_FROM,
            "to": MONTH_TO,
        },
        handler=lambda actor, view, **months: _home(actor, view, months["from"], months["to"]),
        link="/",
        offered=_has_home,
    )
)


def _profitability(actor: Actor, by: str, start: str, end: str) -> dict[str, Any]:
    first, last = _months(start, end)
    p = reports.profitability(actor, by, first, last)  # type: ignore[arg-type]

    def line(item: reports.ProfitLine) -> dict[str, Any]:
        row: dict[str, Any] = {
            "name": item.name or item.name_ar,
            "number": item.number,
            "approved_hours": hours(item.approved_minutes),
            "revenue": figure(item.revenue, "money"),
        }
        if p.cost_visible:
            row |= {
                "cost": figure(item.cost, "money"),
                "margin": figure(item.margin, "money"),
                "margin_percent": figure(item.margin_bp, "percent"),
            }
        return row

    lines = sorted(p.lines, key=lambda item: -(item.revenue.value or 0))[:25]
    return {
        "period": {"from": p.start.isoformat(), "to": p.end.isoformat()},
        "grouped_by": by,
        "lines": [line(item) for item in lines],
        "lines_not_shown": max(0, len(p.lines) - 25),
        "total": line(p.total),
        "cost_and_margin": "shown" if p.cost_visible else "restricted",
    }


register(
    Tool(
        name="profitability",
        description=(
            "Revenue billed, cost and margin by client, agreement or project for whole months (Insights). Amounts "
            "are in EGP. Largest revenue first, at most 25 lines, and the total of everything."
        ),
        properties={
            "by": {"type": "string", "enum": ["client", "agreement", "project"]},
            "from": MONTH_FROM,
            "to": MONTH_TO,
        },
        handler=lambda actor, by, **months: _profitability(actor, by, months["from"], months["to"]),
        link="/insights",
        permissions=(COST_READ,),
        defaults={"by": "client"},
    )
)


def _receivables(actor: Actor) -> dict[str, Any]:
    labels = ("not_due_yet", "late_1_30_days", "late_31_60_days", "late_61_90_days", "late_over_90_days")
    rows = billing.receivables(actor)
    return {
        "as_of": clock.now().date().isoformat(),
        "clients": [
            {
                "client": r.company_name_en or r.company_name_ar,
                "currency": r.currency,
                "owed": amount(r.owed_minor),
                "unallocated_credit": amount(r.credit_minor),
                **{label: amount(v) for label, v in zip(labels, r.buckets_minor, strict=True)},
            }
            for r in rows
        ],
    }


register(
    Tool(
        name="receivables",
        description="What each client owes today, by how late it is, with credit received but not yet allocated.",
        properties={},
        handler=_receivables,
        link="/payments",
        permissions=(PAYMENTS_READ,),
    )
)


def _invoices(actor: Actor, status: str, client: str) -> dict[str, Any]:
    rows = billing_invoices.list_invoices(actor, status=status)
    if client:
        key = client.casefold()
        rows = [r for r in rows if key in r.company_name_en.casefold() or key in r.company_name_ar.casefold()]
    return {
        "invoices": [
            {
                "number": r.number or "draft",
                "status": r.status,
                "client": r.company_name_en or r.company_name_ar,
                "currency": r.currency,
                "total": amount(r.total_minor),
                "owed": amount(r.owed_minor),
                "issued": r.issue_date.isoformat() if r.issue_date else None,
                "due": r.due_date.isoformat() if r.due_date else None,
                "days_late": r.days_late,
                "link": f"/invoices/{r.id}",
            }
            for r in rows[:40]
        ],
        "count": len(rows),
        "not_shown": max(0, len(rows) - 40),
    }


register(
    Tool(
        name="invoices",
        description="Invoices, newest first, at most 40: draft, issued, void, unpaid, late or paid, optionally of one "
        "client (by name).",
        properties={
            "status": {"type": "string", "enum": ["", "draft", "issued", "void", "unpaid", "late", "paid"]},
            "client": {"type": "string", "maxLength": 100, "description": "Part of the client's name; empty: all"},
        },
        handler=_invoices,
        link="/invoices",
        permissions=(INVOICES_READ,),
    )
)


def _tasks(actor: Actor, whose: str, status: str, due_within_days: int, text: str) -> dict[str, Any]:
    rows = delivery_tasks.list_tasks(actor, mine=whose == "mine", status=status, q=text)
    if not status:
        rows = [t for t in rows if t.status != "done"]
    today = clock.now().date()
    if due_within_days:
        limit = today + timedelta(days=due_within_days)
        rows = [t for t in rows if t.due_date is not None and t.due_date <= limit]
    return {
        "today": today.isoformat(),
        "tasks": [
            {
                "id": str(t.id),
                "title": t.title,
                "project": t.project_name,
                "assignee": t.assignee_name,
                "status": t.status,
                "priority": t.priority,
                "due": t.due_date.isoformat() if t.due_date else None,
                "overdue": bool(t.due_date and t.due_date < today and t.status != "done"),
                "estimate_hours": hours(t.estimate_minutes),
                "link": f"/tasks/{t.id}",
            }
            for t in rows[:40]
        ],
        "count": len(rows),
        "not_shown": max(0, len(rows) - 40),
    }


register(
    Tool(
        name="tasks",
        description="Tasks the person may see, soonest due first, at most 40. Open tasks unless a status is given.",
        properties={
            "whose": {"type": "string", "enum": ["mine", "all"]},
            "status": {"type": "string", "enum": ["", "backlog", "to_do", "in_progress", "in_review", "done"]},
            "due_within_days": {"type": "integer", "minimum": 0, "maximum": 365, "description": "0: any due date"},
            "text": {"type": "string", "maxLength": 100, "description": "Words in the title; empty: any"},
        },
        handler=lambda actor, whose, status, due_within_days, text: _tasks(actor, whose, status, due_within_days, text),
        link="/tasks",
        permissions=TASK_READERS,
        defaults={"whose": "mine"},
    )
)


def _clients(actor: Actor, text: str) -> dict[str, Any]:
    rows, more = crm_companies.list_companies(actor, q=text, limit=30)
    return {
        "clients": [
            {
                "id": str(c.id),
                "name": c.name.en or c.name.ar,
                "name_ar": c.name.ar,
                "lifecycle": c.lifecycle,
                "industry": c.industry,
                "owner": c.owner.name if c.owner else None,
                "account_manager": c.account_manager.name if c.account_manager else None,
                "link": f"/clients/{c.id}",
            }
            for c in rows
        ],
        "more": more is not None,
    }


register(
    Tool(
        name="clients",
        description="Companies (clients and prospects), at most 30, optionally matching words of their name.",
        properties={"text": {"type": "string", "maxLength": 100, "description": "Words of the name; empty: any"}},
        handler=_clients,
        link="/clients",
        permissions=(COMPANIES_READ,),
    )
)


def _deals(actor: Actor, outcome: str, text: str) -> dict[str, Any]:
    rows, more = crm_opportunities.list_opportunities(actor, limit=40, q=text, outcome=outcome)
    return {
        "deals": [
            {
                "id": str(o.id),
                "name": o.name,
                "client": o.company.name.en or o.company.name.ar,
                "stage": o.stage.name.en or o.stage.name.ar,
                "outcome": o.stage.outcome,
                "probability_percent": o.probability,
                "value": money(o.value_minor, o.currency),
                "expected_close": o.expected_close.isoformat() if o.expected_close else None,
                "owner": o.owner.name if o.owner else None,
                "link": f"/opportunities/{o.id}",
            }
            for o in rows
        ],
        "more": more is not None,
    }


register(
    Tool(
        name="deals",
        description="Sales opportunities, at most 40: open, won or lost, optionally matching words of their name.",
        properties={
            "outcome": {"type": "string", "enum": ["open", "won", "lost"]},
            "text": {"type": "string", "maxLength": 100, "description": "Words of the name; empty: any"},
        },
        handler=_deals,
        link="/pipeline",
        permissions=(PIPELINE_READ,),
        defaults={"outcome": "open"},
    )
)


def _utilization(actor: Actor, by: str, start: str, end: str) -> dict[str, Any]:
    first, last = _dates(start, end)
    u = reports.utilization(actor, by, first, last)  # type: ignore[arg-type]

    def line(item: reports.UtilizationLine) -> dict[str, Any]:
        return {
            "name": item.name or item.name_ar or "No team",
            "capacity_hours": hours(item.capacity_minutes),
            "leave_hours": hours(item.leave_minutes),
            "logged_hours": hours(item.logged_minutes),
            "billable_hours": hours(item.billable_minutes),
            "utilization_percent": figure(item.utilization_bp, "percent"),
        }

    return {
        "period": {"from": u.start.isoformat(), "to": u.end.isoformat()},
        "lines": [line(item) for item in u.lines[:40]],
        "total": line(u.total),
    }


register(
    Tool(
        name="utilization",
        description="Capacity, leave, logged and billable hours and utilization by person or team (Insights).",
        properties={"by": {"type": "string", "enum": ["person", "unit"]}, "from": MONTH_FROM, "to": MONTH_TO},
        handler=lambda actor, by, **months: _utilization(actor, by, months["from"], months["to"]),
        link="/insights",
        permissions=(SCHEDULE_READ,),
        defaults={"by": "unit"},
    )
)


def _approvals(actor: Actor) -> dict[str, Any]:
    rows = approvals.inbox(actor)
    return {
        "waiting_for_my_decision": [
            {
                "what": r.title_en or r.title_ar,
                "summary": r.summary or r.summary_ar,
                "requested_by": r.requester,
                "since": r.created_at.date().isoformat(),
                "link": r.link,
            }
            for r in rows[:30]
        ],
        "count": len(rows),
    }


register(
    Tool(
        name="approvals_waiting",
        description="Requests waiting for the person's decision (leave, timesheets, expenses, agreements, invoices).",
        properties={},
        handler=_approvals,
        link="/approvals",
    )
)


def _people(actor: Actor, text: str) -> dict[str, Any]:
    words = text.casefold().split()
    rows = [p for p in delivery_tasks.staffing(actor) if all(w in p.name.casefold() for w in words)]
    return {"people": [{"id": str(p.membership_id), "name": p.name} for p in rows[:40]], "more": len(rows) > 40}


register(
    Tool(
        name="people",
        description="Colleagues the person may plan work for (assign tasks to, book), with their ids, at most 40.",
        properties={"text": {"type": "string", "maxLength": 100, "description": "Words of the name; empty: any"}},
        handler=_people,
        link="/people",
        permissions=(*TASK_READERS, SCHEDULE_READ),
    )
)


def _projects(actor: Actor, status: str, text: str) -> dict[str, Any]:
    rows = delivery_projects.list_projects(actor, status=status, q=text)
    return {
        "projects": [
            {
                "id": str(p.id),
                "number": p.number,
                "name": p.name,
                "client": p.company_name_en or p.company_name_ar or None,
                "manager": p.manager_name,
                "status": p.status,
                "due": p.due_date.isoformat(),
                "open_tasks": p.open_tasks,
                "link": f"/projects/{p.id}",
            }
            for p in rows[:40]
        ],
        "more": len(rows) > 40,
    }


register(
    Tool(
        name="projects",
        description="Projects the person may see, with ids, at most 40, optionally by status or words of the name.",
        properties={
            "status": {"type": "string", "enum": ["", "planning", "active", "on_hold", "closed", "cancelled"]},
            "text": {"type": "string", "maxLength": 100, "description": "Words of the name; empty: any"},
        },
        handler=_projects,
        link="/projects",
        permissions=(PROJECTS_READ,),
    )
)


def _bookings(actor: Actor, week_of: str, text: str) -> dict[str, Any]:
    day = date.fromisoformat(week_of) if week_of else clock.now().date()
    words = text.casefold().split()
    rows = [
        b
        for b in resourcing.list_bookings(actor, day, 4)
        if all(w in f"{b.person_name} {b.work_name}".casefold() for w in words)
    ]
    return {
        "bookings": [
            {
                "id": str(b.id),
                "person": b.person_name or None,
                "role": (b.job_role.name_en or b.job_role.name_ar) if b.job_role else None,
                "work": b.work_name or None,
                "week_of": b.week_start.isoformat(),
                "hours": hours(b.minutes),
                "confidence": b.confidence,
                "may_change": b.can_edit,
            }
            for b in rows[:60]
        ],
        "more": len(rows) > 60,
    }


register(
    Tool(
        name="bookings",
        description="Booked work (the schedule) for four weeks from a week, with ids, optionally matching a person or "
        "the work by name.",
        properties={
            "week_of": {
                "type": "string",
                "pattern": DAY_OR_EMPTY,
                "description": "A day, YYYY-MM-DD; empty: this week",
            },
            "text": {"type": "string", "maxLength": 100, "description": "Words of a person's or work's name"},
        },
        handler=_bookings,
        link="/schedule",
        permissions=(SCHEDULE_READ,),
    )
)


def source_of(name: str) -> dict[str, str]:
    tool = REGISTRY.get(name)
    return {"tool": name, "link": tool.link if tool else ""}
