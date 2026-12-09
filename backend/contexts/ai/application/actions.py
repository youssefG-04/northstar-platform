"""The assistant's write tools (S1.11 part 2; FR-AI-01; SOD-6; AI_GOVERNANCE §4, "record change proposals").

Each one makes its change through the owning context's own service, as the person, so every rule of that service
applies (D-1 assignment, D-2 tasks with deliverables, N-12 leave, scope of the pipeline). When the model calls one,
the change runs in a savepoint that is rolled back (`tools._dry_run`); the person confirms the proposal to make it.

They only plan work and draft records. They never send anything to anyone outside, approve, issue, pay or decide
about people: an expense stays a draft until its owner submits it, a follow-up is planned and never sent.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from contexts.crm.application import activities as crm_activities
from contexts.delivery.application import tasks as delivery_tasks
from contexts.expenses.application import expenses as expense_claims
from contexts.iam.policy import Actor
from contexts.resourcing.application import bookings as resourcing
from kernel.problems import Problem

from .tools import DAY_OR_EMPTY, ID, ID_OR_EMPTY, Effect, Shown, Tool, register
from .tools import hours as in_hours

TASKS_ASSIGN = "delivery.tasks:assign"
TASKS_WORK = "delivery.tasks:work"
SCHEDULE_MANAGE = "resourcing.schedule:manage"
EXPENSES_SUBMIT = "finance.expenses:submit"
PIPELINE_MANAGE = "crm.pipeline:manage"
PRIORITIES = ["low", "medium", "high", "urgent"]
CATEGORIES = ["travel", "accommodation", "meals", "production", "software", "printing", "other"]
DAY = r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$"
WHEN = r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])T([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?(Z|[+-]\d{2}:\d{2})$"
AMOUNT = r"^\d{1,9}(\.\d{1,2})?$"


def _nothing(field: str) -> Problem:
    return Problem("validation.invalid", errors=[{"field": field, "code": "nothing_to_change"}])


def _id(value: str) -> uuid.UUID | None:
    return uuid.UUID(value) if value else None


# tasks ----------------------------------------------------------------------------------------------------------------


def _task_fields(t: delivery_tasks.TaskView) -> dict[str, Shown]:
    return {
        "title": ("text", t.title),
        "project": ("text", t.project_name),
        "assignee": ("person", t.assignee_name),
        "priority": ("priority", t.priority),
        "due": ("date", t.due_date.isoformat() if t.due_date else ""),
    }


def _task_effect(t: delivery_tasks.TaskView) -> Effect:
    return Effect(t.title, _task_fields(t), f"/tasks/{t.id}")


def _task_now(actor: Actor, task_id: str, **_: Any) -> tuple[dict[str, Shown], int | None]:
    t = delivery_tasks.get_task(actor, uuid.UUID(task_id))
    return _task_fields(t), t.version


def _change_task(
    actor: Actor, lock: int | None, task_id: str, assignee_id: str, priority: str, due_date: str
) -> Effect:
    data: dict[str, Any] = {}
    if assignee_id:
        data["assignee_id"] = assignee_id
    if priority:
        data["priority"] = priority
    if due_date:
        data["due_date"] = due_date
    if not data:
        raise _nothing("task_id")
    return _task_effect(delivery_tasks.update_task(actor, uuid.UUID(task_id), data, lock=lock))


register(
    Tool(
        name="change_task",
        description="Propose a change to a task: give it to someone else, change its priority or its due date. "
        "Empty fields stay as they are. The person confirms before anything changes.",
        properties={
            "task_id": {"type": "string", "pattern": ID, "description": "The task's id, from the tasks tool"},
            "assignee_id": {"type": "string", "pattern": ID_OR_EMPTY, "description": "From the people tool"},
            "priority": {"type": "string", "enum": ["", *PRIORITIES]},
            "due_date": {"type": "string", "pattern": DAY_OR_EMPTY, "description": "YYYY-MM-DD"},
        },
        handler=_change_task,
        link="/tasks",
        permissions=(TASKS_WORK, TASKS_ASSIGN),
        writes=True,
        current=_task_now,
    )
)


def _create_task(
    actor: Actor, lock: int | None, title: str, project_id: str, assignee_id: str, priority: str, due_date: str
) -> Effect:
    data: dict[str, Any] = {"title": title, "priority": priority or "medium"}
    if project_id:
        data["project_id"] = project_id
    if assignee_id:
        data["assignee_id"] = assignee_id
    if due_date:
        data["due_date"] = due_date
    return _task_effect(delivery_tasks.create_task(actor, data))


register(
    Tool(
        name="create_task",
        description="Propose a new task, optionally on a project, for someone, with a priority and a due date. "
        "The person confirms before it is created.",
        properties={
            "title": {"type": "string", "maxLength": 300},
            "project_id": {
                "type": "string",
                "pattern": ID_OR_EMPTY,
                "description": "From the projects tool; empty: none",
            },
            "assignee_id": {
                "type": "string",
                "pattern": ID_OR_EMPTY,
                "description": "From the people tool; empty: none",
            },
            "priority": {"type": "string", "enum": ["", *PRIORITIES], "description": "Empty: medium"},
            "due_date": {"type": "string", "pattern": DAY_OR_EMPTY, "description": "YYYY-MM-DD; empty: none"},
        },
        handler=_create_task,
        link="/tasks",
        permissions=(TASKS_ASSIGN,),
        writes=True,
    )
)


# bookings -------------------------------------------------------------------------------------------------------------


def _booking_fields(b: resourcing.BookingView) -> dict[str, Shown]:
    role = (b.job_role.name_en or b.job_role.name_ar) if b.job_role else ""
    return {
        "work": ("text", b.work_name),
        "person": ("person", b.person_name or role),
        "week_of": ("date", b.week_start.isoformat()),
        "hours": ("hours", in_hours(b.minutes)),
    }


def _booking_now(actor: Actor, booking_id: str, **_: Any) -> tuple[dict[str, Shown], int | None]:
    b = resourcing.get_booking(actor, uuid.UUID(booking_id))
    return _booking_fields(b), b.version


def _move_booking(actor: Actor, lock: int | None, booking_id: str, week_of: str, person_id: str, hours: int) -> Effect:
    changes: dict[str, Any] = {}
    if week_of:
        changes["week_start"] = date.fromisoformat(week_of)
    if person_id:
        changes["membership_id"], changes["job_role_id"] = uuid.UUID(person_id), None
    if hours:
        changes["minutes"] = hours * 60
    if not changes:
        raise _nothing("booking_id")
    b = resourcing.update(actor, uuid.UUID(booking_id), changes, lock=lock)
    return Effect(b.work_name or b.person_name, _booking_fields(b), "/schedule")


register(
    Tool(
        name="move_booking",
        description="Propose moving booked work: to another week, to another person, or to a different number of "
        "hours. Empty fields stay as they are. The person confirms before anything changes.",
        properties={
            "booking_id": {"type": "string", "pattern": ID, "description": "From the bookings tool"},
            "week_of": {"type": "string", "pattern": DAY_OR_EMPTY, "description": "A day of the new week, YYYY-MM-DD"},
            "person_id": {"type": "string", "pattern": ID_OR_EMPTY, "description": "From the people tool"},
            "hours": {"type": "integer", "minimum": 0, "maximum": 168, "description": "Hours that week; 0: unchanged"},
        },
        handler=_move_booking,
        link="/schedule",
        permissions=(SCHEDULE_MANAGE,),
        writes=True,
        current=_booking_now,
    )
)


# expenses -------------------------------------------------------------------------------------------------------------


def _draft_expense(
    actor: Actor,
    lock: int | None,
    description: str,
    category: str,
    spent_on: str,
    amount: str,
    currency: str,
    project_id: str,
) -> Effect:
    e = expense_claims.create(
        actor,
        {
            "description": description,
            "category": category,
            "spent_on": date.fromisoformat(spent_on),
            "currency": currency,
            "amount_minor": int(Decimal(amount) * 100),
            "project_id": _id(project_id),
            "rebill": False,
        },
    )
    return Effect(
        e.description,
        {
            "description": ("text", e.description),
            "category": ("category", e.category),
            "spent_on": ("date", e.spent_on.isoformat()),
            "amount": ("money", f"{Decimal(e.amount_minor) / 100:.2f} {e.currency}"),
            "project": ("text", e.project_name),
        },
        "/expenses",
    )


register(
    Tool(
        name="draft_expense",
        description="Propose a draft expense claim of the person's own. It stays a draft: they add the receipt and "
        "submit it themselves. The person confirms before the draft is made.",
        properties={
            "description": {"type": "string", "maxLength": 300},
            "category": {"type": "string", "enum": CATEGORIES},
            "spent_on": {"type": "string", "pattern": DAY, "description": "YYYY-MM-DD"},
            "amount": {"type": "string", "pattern": AMOUNT, "description": "In currency units, e.g. 1250.50"},
            "currency": {"type": "string", "pattern": r"^[A-Z]{3}$", "description": "ISO code, e.g. EGP"},
            "project_id": {"type": "string", "pattern": ID_OR_EMPTY, "description": "A project they work on; or empty"},
        },
        handler=_draft_expense,
        link="/expenses",
        permissions=(EXPENSES_SUBMIT,),
        defaults={"currency": "EGP"},
        writes=True,
    )
)


# sales follow-ups -----------------------------------------------------------------------------------------------------


def _plan_follow_up(
    actor: Actor,
    lock: int | None,
    kind: str,
    subject: str,
    due_at: str,
    notes: str,
    company_id: str,
    opportunity_id: str,
) -> Effect:
    if not company_id and not opportunity_id:
        raise Problem("validation.invalid", errors=[{"field": "company_id", "code": "required"}])
    when = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
    links = {"company_id": _id(company_id), "contact_id": None, "lead_id": None, "opportunity_id": _id(opportunity_id)}
    a = crm_activities.create_activity(
        actor, {"kind": kind, "subject": subject, "due_at": when, "notes": notes}, links=links
    )
    link = f"/opportunities/{a.opportunity_id}" if a.opportunity_id else f"/clients/{a.company_id}"
    return Effect(
        a.subject,
        {
            "kind": ("activity", a.kind),
            "subject": ("text", a.subject),
            "due": ("datetime", a.due_at.isoformat() if a.due_at else ""),
            "owner": ("person", a.owner.name if a.owner else ""),
            "notes": ("text", a.notes),
        },
        link,
    )


register(
    Tool(
        name="plan_follow_up",
        description="Propose a planned call, meeting, email or to-do with a client or about a deal. It is only "
        "planned in Northstar: nothing is sent to anyone. The person confirms before it is planned.",
        properties={
            "kind": {"type": "string", "enum": ["call", "meeting", "email", "task"]},
            "subject": {"type": "string", "maxLength": 200},
            "due_at": {"type": "string", "pattern": WHEN, "description": "YYYY-MM-DDTHH:MM with the UTC offset"},
            "notes": {"type": "string", "maxLength": 2000, "description": "A draft message or agenda; may be empty"},
            "company_id": {"type": "string", "pattern": ID_OR_EMPTY, "description": "From the clients tool"},
            "opportunity_id": {"type": "string", "pattern": ID_OR_EMPTY, "description": "From the deals tool"},
        },
        handler=_plan_follow_up,
        link="/pipeline",
        permissions=(PIPELINE_MANAGE,),
        writes=True,
    )
)
