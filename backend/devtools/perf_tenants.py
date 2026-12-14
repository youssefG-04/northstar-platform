"""The many small agencies of the performance dataset (S1.13 part 3b; TEST_STRATEGY §5), beside Atlas Agency.

- PT-2: 20 billing studios with 200 agreements each, everything due this month: a retainer's monthly fee, a fixed fee's
  instalment, or an hourly agreement's approved time of last week. E-invoicing is on, as in Egypt, so every invoice
  issued gets its submission.
- PT-3: 300 team studios of 20 people, each with last week's timesheet filled in and not yet submitted.
- PT-4: 679 quiet studios of 3 people, so that with Atlas and the others there are 1,000 organizations; one person
  of each small organization works through PT-4 while Atlas floods the assistant and exports.

Structure goes through the application, as in perf_seed; time and timesheets are inserted in bulk.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from allauth.account.models import EmailAddress
from allauth.mfa.totp.internal.auth import TOTP

from contexts.iam.models import Identity
from contexts.iam.policy import load_actor
from contexts.iam.services import bootstrap_organization
from kernel import clock, ids
from kernel.tenancy import tenant_context

from .management.commands.e2e_reset import EINVOICING, _agreement, member

BILLING_STUDIOS = 20
AGREEMENTS_PER_STUDIO = 200
CLIENTS_PER_STUDIO = 40
BILLING_STAFF = 5
TEAM_STUDIOS = 300
TEAM_SIZE = 20  # the Owner and 19 staff
QUIET_STUDIOS = 679  # 1 + 20 + 300 + 679 = 1,000 organizations (PT-4)
QUIET_SIZE = 3
HOURLY = 60_000  # EGP minor units an hour
ADDRESS = {"kind": "B", "country": "EG", "governorate": "Cairo", "city": "Maadi", "street": "Road 9", "building": "12"}


@dataclass(frozen=True)
class Studio:
    organization: uuid.UUID
    legal_entity: uuid.UUID
    finance_email: str
    finance_membership: uuid.UUID
    agreements: int
    staff_email: str
    staff_membership: uuid.UUID


def identity(email: str, hashed: str, totp: str | None = None) -> Identity:
    """A verified identity with the dataset's password hash (hashing one per person would take minutes)."""
    person = Identity.objects.create_user(email, None)
    Identity.objects.filter(id=person.id).update(password=hashed)
    EmailAddress.objects.create(user=person, email=email, verified=True, primary=True)
    if totp:
        TOTP.activate(person, totp)
    return person


def week_start(day: date) -> date:
    return day - timedelta(days=(day.weekday() + 1) % 7)  # Sunday, the default work week's first day


def _at(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), UTC)


def _entity(actor: Any, name: str, prefix: str) -> tuple[Any, Any]:
    from contexts.finance.application import setup as finance

    entity = finance.save_entity(
        actor,
        None,
        {
            "name_en": f"{name} LLC",
            "name_ar": f"{name} ذ.م.م",
            "country": "EG",
            "base_currency": "EGP",
            "prefix": prefix,
            "tax_registration": "555-444-333",
            "address": "1 Corniche, Cairo",
        },
    )
    vat = finance.save_tax_code(
        actor,
        None,
        {
            "legal_entity_id": str(entity.id),
            "code": "VAT14",
            "name_en": "VAT 14%",
            "name_ar": "ضريبة القيمة المضافة ١٤٪",
            "rates": [{"rate_bp": 1400, "valid_from": "2017-07-01"}],
        },
    )
    return entity, vat


def billing_studios(hashed: str, totp: str, today: date, log: Any) -> list[Studio]:
    from contexts.billing.application import einvoices
    from contexts.billing.models import ClientTaxAddress
    from contexts.commercial.application import catalogue
    from contexts.commercial.models import Agreement, CostRate
    from contexts.crm.application import companies
    from contexts.delivery.models import Project, ProjectMember, Task
    from contexts.resourcing.models import TimeEntry, Timesheet

    month = today.replace(day=1)
    last_week = week_start(today) - timedelta(days=7)
    days = [last_week + timedelta(days=d) for d in range(5)]  # Sunday to Thursday
    studios = []
    for k in range(1, BILLING_STUDIOS + 1):
        name = f"Billing Studio {k:02d}"
        owner_identity = identity(f"billing-{k:02d}-owner@perf.test", hashed, totp)
        studio, owner = bootstrap_organization(name, owner_identity)
        finance_email = f"billing-{k:02d}-finance@perf.test"
        finance = member(studio.id, identity(finance_email, hashed, totp), "finance_manager")
        staff = [
            member(studio.id, identity(f"billing-{k:02d}-staff-{i + 1}@perf.test", hashed), "team_member")
            for i in range(BILLING_STAFF)
        ]
        with tenant_context(studio.id):
            actor = load_actor(owner, mfa_enabled=True)
            entity, vat = _entity(actor, name, "BS")
            einvoices.save_profile(actor, entity.id, EINVOICING)
            designer = catalogue.save_job_role(actor, None, {"name_en": "Designer", "name_ar": "مصمم"}).id
            CostRate.objects.create(job_role_id=designer, currency="EGP", cost_minor=25_000, valid_from=month)
            clients = [
                companies.create_company(
                    actor,
                    {"name_en": f"Client {c + 1:02d} of {name}", "lifecycle": "client", "tax_id": f"{200_000_000 + c}"},
                ).id
                for c in range(CLIENTS_PER_STUDIO)
            ]
            ClientTaxAddress.objects.bulk_create([ClientTaxAddress(company_id=c, **ADDRESS) for c in clients])
            hourly: list[uuid.UUID] = []
            for i in range(AGREEMENTS_PER_STUDIO):
                kind = ("retainer", "tm", "fixed")[i % 3]
                line = {
                    "description_en": "Design hours",
                    "unit": "hour",
                    "quantity": "20",
                    "unit_price_minor": HOURLY,
                    "tax_code_id": str(vat.id),
                }
                terms: dict[str, Any] = {"lines": [line], "start_date": month.isoformat()}
                if kind == "retainer":
                    terms["retainer_fee_minor"] = 3_000_000
                if kind == "fixed":
                    terms["billing"] = [
                        {
                            "due_date": (month + timedelta(days=4)).isoformat(),
                            "description": "On signature",
                            "amount_minor": 2_280_000,
                        },
                        {
                            "due_date": (month + timedelta(days=60)).isoformat(),
                            "description": "On delivery",
                            "amount_minor": 2_280_000,
                        },
                    ]
                if kind == "tm":
                    terms["start_date"] = (month - timedelta(days=60)).replace(day=1).isoformat()
                begins = date.fromisoformat(terms["start_date"])
                with clock.use_clock(clock.FrozenClock(_at(begins))):
                    made = _agreement(actor, clients[i % len(clients)], f"Agreement {i + 1}", kind, terms, 2_400_000)
                if kind == "tm":
                    hourly.append(made)
            # last week's approved time on the hourly agreements: two hours a day, a project each, nothing billed
            sheets = {
                s.id: Timesheet(
                    id=ids.uuid7(),
                    membership_id=s.id,
                    week_start=last_week,
                    status="approved",
                    submitted_at=_at(days[-1]),
                    decided_by_id=owner.id,
                    decided_at=_at(days[-1] + timedelta(days=1)),
                )
                for s in staff
            }
            projects, tasks, members, entries = [], [], [], []
            agreement_client = dict(Agreement.objects.filter(id__in=hourly).values_list("id", "company_id"))
            for n, agreement in enumerate(hourly):
                who = staff[n % len(staff)]
                project = Project(
                    id=ids.uuid7(),
                    number=f"PJ-{month.year}-{n + 1:04d}",
                    name=f"Hourly work {n + 1}",
                    company_id=agreement_client[agreement],
                    agreement_id=agreement,
                    billable=True,
                    manager_id=owner.id,
                    start_date=month - timedelta(days=60),
                    due_date=month + timedelta(days=90),
                    status="active",
                    created_by_id=owner.id,
                )
                task = Task(
                    id=ids.uuid7(),
                    project_id=project.id,
                    title="Design work",
                    assignee_id=who.id,
                    job_role_id=designer,
                    status="in_progress",
                    created_by_id=owner.id,
                )
                projects.append(project)
                tasks.append(task)
                members.append(ProjectMember(project_id=project.id, membership_id=who.id))
                for day in days[n % 3 :: 3] or days[:1]:
                    entries.append(
                        TimeEntry(
                            timesheet_id=sheets[who.id].id,
                            membership_id=who.id,
                            task_id=task.id,
                            project_id=project.id,
                            date=day,
                            minutes=120,
                            billable=True,
                            job_role_id=designer,
                            sell_currency="EGP",
                            sell_minor_per_hour=HOURLY,
                            cost_minor_per_hour=25_000,
                            created_by_id=who.id,
                        )
                    )
            Project.objects.bulk_create(projects)
            Task.objects.bulk_create(tasks)
            ProjectMember.objects.bulk_create(members)
            Timesheet.objects.bulk_create(list(sheets.values()))
            TimeEntry.objects.bulk_create(entries)
        studios.append(
            Studio(
                studio.id,
                entity.id,
                finance_email,
                finance.id,
                AGREEMENTS_PER_STUDIO,
                f"billing-{k:02d}-staff-1@perf.test",
                staff[0].id,
            )
        )
        log(f"billing studio {k}: {AGREEMENTS_PER_STUDIO} agreements")
    return studios


def small_studios(hashed: str, today: date, log: Any, *, label: str, count: int, size: int) -> list[dict[str, str]]:
    """Studios of `size` people (the Owner and staff) and each one's staff, with last week filled in (seven hours a
    working day) and still open. `label` names them: "team" (PT-3) or "quiet" (PT-4)."""
    from contexts.delivery.application import projects as delivery
    from contexts.delivery.models import ProjectMember, Task
    from contexts.people.application.profiles import ensure_profiles
    from contexts.resourcing.models import TimeEntry, Timesheet

    last_week = week_start(today) - timedelta(days=7)
    days = [last_week + timedelta(days=d) for d in range(5)]
    out: list[dict[str, str]] = []
    for k in range(count):
        owner_identity = identity(f"{label}-{k:03d}-owner@perf.test", hashed)
        studio, owner = bootstrap_organization(f"{label.title()} Studio {k:03d}", owner_identity)
        staff = [
            (
                f"{label}-{k:03d}-staff-{i + 1:02d}@perf.test",
                member(studio.id, identity(f"{label}-{k:03d}-staff-{i + 1:02d}@perf.test", hashed), "team_member"),
            )
            for i in range(size - 1)
        ]
        with tenant_context(studio.id):
            ensure_profiles()
            actor = load_actor(owner, mfa_enabled=True)
            project = delivery.create_project(
                actor,
                {"name": "Studio work", "billable": False, "start_date": (last_week - timedelta(days=30)).isoformat()},
            )
            tasks = {
                m.id: Task(
                    id=ids.uuid7(),
                    project_id=project.id,
                    title=f"Work of {email}",
                    assignee_id=m.id,
                    status="in_progress",
                    created_by_id=owner.id,
                )
                for email, m in staff
            }
            sheets = {m.id: Timesheet(id=ids.uuid7(), membership_id=m.id, week_start=last_week) for _, m in staff}
            Task.objects.bulk_create(list(tasks.values()))
            ProjectMember.objects.bulk_create(
                [ProjectMember(project_id=project.id, membership_id=m.id) for _, m in staff]
            )
            Timesheet.objects.bulk_create(list(sheets.values()))
            TimeEntry.objects.bulk_create(
                [
                    TimeEntry(
                        timesheet_id=sheets[m.id].id,
                        membership_id=m.id,
                        task_id=tasks[m.id].id,
                        project_id=project.id,
                        date=day,
                        minutes=420,
                        created_by_id=m.id,
                    )
                    for _, m in staff
                    for day in days
                ]
            )
        out += [
            {
                "email": email,
                "membership": str(m.id),
                "organization": str(studio.id),
                "week_start": last_week.isoformat(),
            }
            for email, m in staff
        ]
        if (k + 1) % 100 == 0 or k + 1 == count:
            log(f"{label} studios: {k + 1}")
    return out
