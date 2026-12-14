"""The performance dataset (S1.13 part 3; TEST_STRATEGY §5): Atlas Agency, 150 staff with three years of history,
and the small agencies of PT-2 and PT-3 beside it (devtools/perf_tenants.py).

Refuses to run unless the database name ends in "_perf". The structure (people, teams, the catalogue, clients and their
agreements) goes through the application, as the e2e seed does. The history (projects, tasks, timesheets and time,
invoices and payments, expenses, bookings) is inserted in bulk, marked billed the way an invoice run marks it, so a run
today bills only what is due now. The numbers are fixed by a seeded random generator: every run on the same day builds
the same agency (the history ends today, so the counts move a little from day to day).
Writes the people and the fixed development-only credentials to --out for the load tests (tools/perf).
"""

import json
import random
import time as stopwatch
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from allauth.mfa.totp.internal.auth import TOTP
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from contexts.crm.application import companies
from contexts.iam.models import Identity, Membership
from contexts.iam.policy import load_actor
from contexts.iam.services import bootstrap_organization
from contexts.org.application import commands as org
from devtools import perf_tenants
from kernel import clock, ids
from kernel.tenancy import tenant_context

from .e2e_reset import PASSWORD, _agreement, identity, member, recreate_database

TOTP_SECRET = "KBSWY3DPEHPK3PXPKBSWY3DPEHPK3PXP"  # noqa: S105  # gitleaks:allow - fixed perf-only TOTP secret
YEARS = 3
AI_CAP = 200  # Atlas's monthly questions: PT-4's flood reaches it
SEED = 20261213

# (role, how many); 150 in all. Privileged roles sign in with a TOTP code.
ROLES = [
    ("owner", 1), ("agency_admin", 1), ("executive", 1), ("operations_manager", 1), ("finance_manager", 1),
    ("finance_staff", 3), ("hr_manager", 1), ("department_head", 4), ("project_manager", 12),
    ("account_manager", 8), ("sales_manager", 1), ("sales_rep", 6), ("team_lead", 10), ("team_member", 100),
]  # fmt: skip
PRIVILEGED = {"owner", "agency_admin", "finance_manager", "hr_manager"}
LOGS_TIME = {"team_member", "team_lead", "department_head", "project_manager"}
# (English, Arabic, sell and cost per hour in EGP minor units)
JOB_ROLES = [
    ("Designer", "مصمم", 60_000, 25_000), ("Video editor", "محرر فيديو", 80_000, 32_000),
    ("Copywriter", "كاتب محتوى", 50_000, 20_000), ("Developer", "مطور", 90_000, 40_000),
    ("Strategist", "مخطط استراتيجي", 110_000, 45_000),
]  # fmt: skip
TEAMS = [("Design", "التصميم"), ("Video", "الفيديو"), ("Content", "المحتوى"), ("Web", "الويب"),
         ("Strategy", "الاستراتيجية")]  # fmt: skip
CLIENT_WORDS = [
    ("Nile", "النيل"), ("Delta", "الدلتا"), ("Sinai", "سيناء"), ("Giza", "الجيزة"), ("Luxor", "الأقصر"),
    ("Aswan", "أسوان"), ("Red Sea", "البحر الأحمر"), ("Cairo", "القاهرة"), ("Alexandria", "الإسكندرية"),
    ("Oasis", "الواحة"),
]  # fmt: skip
CLIENT_KINDS = [
    ("Foods", "للأغذية", "Food and beverage"), ("Bank", "بنك", "Banking"), ("Telecom", "للاتصالات", "Telecom"),
    ("Pharma", "للأدوية", "Pharmaceuticals"), ("Resorts", "للمنتجعات", "Hospitality"),
    ("Motors", "موتورز", "Automotive"), ("Textiles", "للنسيج", "Textiles"), ("Schools", "للتعليم", "Education"),
]  # fmt: skip
COMPANIES = 80  # every pair of CLIENT_WORDS and CLIENT_KINDS once
AGREEMENTS = 120  # 40 of each kind
PROJECTS_A_MONTH = 10
TASKS_PER_PROJECT = (15, 30)
BATCH = 5_000


@dataclass
class Person:
    membership: Membership
    email: str
    role: str
    totp: bool
    job_role: int = 0  # index into JOB_ROLES
    team: int = 0


@dataclass
class Plan:
    """What the bulk part needs from the structure."""

    owner: Membership
    people: list[Person]
    job_roles: list[uuid.UUID]
    teams: list[uuid.UUID]
    entity: uuid.UUID
    vat: uuid.UUID
    company_ids: list[uuid.UUID]
    agreements: list[tuple[uuid.UUID, uuid.UUID, str, date]] = field(default_factory=list)  # id, company, kind, start
    acts: dict[str, dict[str, list[str]]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(list)))
    ids: dict[str, list[str]] = field(default_factory=dict)


def _working(day: date) -> bool:
    return day.weekday() not in (4, 5)  # Friday and Saturday: Egypt's weekend (the default work week)


def _week_start(day: date) -> date:
    return day - timedelta(days=(day.weekday() + 1) % 7)  # Sunday


def _months(first: date, last: date) -> list[date]:
    out, day = [], first.replace(day=1)
    while day <= last:
        out.append(day)
        day = (day + timedelta(days=32)).replace(day=1)
    return out


def _structure(rng: random.Random, start: date) -> tuple[Any, Plan]:
    from contexts.commercial.application import catalogue
    from contexts.commercial.models import CostRate
    from contexts.finance.application import setup as finance

    hashed = make_password(PASSWORD)  # one hash for all: hashing 150 passwords would take minutes
    people: list[Person] = []
    owner_identity = identity("owner@perf.test")
    TOTP.activate(owner_identity, TOTP_SECRET)
    atlas, owner = bootstrap_organization("Atlas Agency", owner_identity)
    people.append(Person(owner, "owner@perf.test", "owner", True))
    n = 0
    for role, count in ROLES:
        for _ in range(count if role != "owner" else 0):
            n += 1
            email = f"{role.replace('_', '-')}-{n:03d}@perf.test"
            person = Identity.objects.create_user(email, None)
            Identity.objects.filter(id=person.id).update(password=hashed)
            from allauth.account.models import EmailAddress

            EmailAddress.objects.create(user=person, email=email, verified=True, primary=True)
            if role in PRIVILEGED:
                TOTP.activate(person, TOTP_SECRET)
            people.append(Person(member(atlas.id, person, role), email, role, role in PRIVILEGED))

    with tenant_context(atlas.id):
        actor = load_actor(owner, mfa_enabled=True)
        entity = finance.save_entity(actor, None, {
            "name_en": "Atlas Agency LLC", "name_ar": "وكالة أطلس ذ.م.م", "country": "EG", "base_currency": "EGP",
            "prefix": "AT", "tax_registration": "987-654-321", "address": "5 Tahrir Square, Cairo",
        })  # fmt: skip
        vat = finance.save_tax_code(actor, None, {
            "legal_entity_id": str(entity.id), "code": "VAT14", "name_en": "VAT 14%",
            "name_ar": "ضريبة القيمة المضافة ١٤٪", "rates": [{"rate_bp": 1400, "valid_from": "2017-07-01"}],
        })  # fmt: skip
        job_roles = []
        for en, ar, _, cost in JOB_ROLES:
            role_id = catalogue.save_job_role(actor, None, {"name_en": en, "name_ar": ar}).id
            CostRate.objects.create(job_role_id=role_id, currency="EGP", cost_minor=cost, valid_from=start)
            job_roles.append(role_id)
        delivery = org.create_unit(actor, kind="department", name_en="Delivery", name_ar="التنفيذ", parent_id=None).id
        teams = [org.create_unit(actor, kind="team", name_en=en, name_ar=ar, parent_id=delivery).id for en, ar in TEAMS]
        for i, worker in enumerate(p for p in people if p.role in LOGS_TIME):
            worker.team = i % len(TEAMS)
            worker.job_role = worker.team  # Design team: designers, and so on
            org.place_member(actor, teams[worker.team], worker.membership.id, "follow")
        managers = [p.membership.id for p in people if p.role == "account_manager"]
        company_ids = []
        for i in range(COMPANIES):
            word, kind = CLIENT_WORDS[i % len(CLIENT_WORDS)], CLIENT_KINDS[(i // len(CLIENT_WORDS)) % len(CLIENT_KINDS)]
            company = companies.create_company(
                actor,
                {"name_en": f"{word[0]} {kind[0]}", "name_ar": f"{word[1]} {kind[1]}",
                 "lifecycle": "client", "industry": kind[2], "tax_id": f"{100_000_000 + i}"},
                account_manager_id=managers[i % len(managers)],
            )  # fmt: skip
            company_ids.append(company.id)
        from contexts.people.application.profiles import ensure_profiles

        ensure_profiles()
    plan = Plan(owner, people, job_roles, teams, entity.id, vat.id, company_ids)
    return atlas, plan


def _agreements(plan: Plan, rng: random.Random, start: date, today: date) -> None:
    """40 retainers, 40 hourly and 40 fixed-fee agreements, starting over the three years."""
    actor = load_actor(plan.owner, mfa_enabled=True)
    span = (today - start).days - 60
    for i in range(AGREEMENTS):
        kind = ("retainer", "tm", "fixed")[i % 3]
        company = plan.company_ids[i % len(plan.company_ids)]
        begins = (start + timedelta(days=rng.randrange(span))).replace(day=1)
        line = {"description_en": "Agency hours", "unit": "hour", "quantity": "100", "unit_price_minor": 60_000,
                "tax_code_id": str(plan.vat)}  # fmt: skip
        terms: dict[str, Any] = {"lines": [line], "start_date": begins.isoformat()}
        if kind == "retainer":
            terms["retainer_fee_minor"] = rng.choice((3_000_000, 4_500_000, 6_000_000))
        if kind == "fixed":
            terms["billing"] = [
                {"due_date": (begins + timedelta(days=45 * k)).isoformat(), "description": f"Milestone {k + 1}",
                 "amount_minor": 2_000_000}
                for k in range(4)
            ]  # fmt: skip
        with clock.use_clock(clock.FrozenClock(datetime.combine(begins, datetime.min.time(), UTC))):
            made = _agreement(actor, company, f"{('Retainer', 'Hourly work', 'Campaign')[i % 3]} {i + 1}", kind,
                              terms, 6_000_000)  # fmt: skip
        plan.agreements.append((made, company, kind, begins))


@dataclass
class _Bulk:
    rows: dict[str, list[Any]] = field(default_factory=lambda: defaultdict(list))

    def add(self, obj: Any) -> None:
        self.rows[type(obj).__name__].append(obj)

    def save(self, *names: str) -> None:
        for name in names:
            objs = self.rows.pop(name, [])
            if objs:
                type(objs[0]).objects.bulk_create(objs, batch_size=BATCH)


def _history(plan: Plan, rng: random.Random, start: date, today: date, log: Any) -> dict[str, int]:
    from contexts.billing.application.invoices import SERIES
    from contexts.billing.models import Allocation, Invoice, InvoiceLine, Payment
    from contexts.commercial.models import BillingItem
    from contexts.delivery.models import BudgetLine, Project, ProjectMember, Task
    from contexts.expenses.models import Expense
    from contexts.finance.application import setup as finance
    from contexts.resourcing.models import Booking, TimeEntry, Timesheet

    bulk = _Bulk()
    owner = plan.owner.id
    pms = [p for p in plan.people if p.role == "project_manager"]
    workers = [p for p in plan.people if p.role in LOGS_TIME]
    by_team: dict[int, list[Person]] = defaultdict(list)
    for w in workers:
        by_team[w.team].append(w)
    rates = {i: (sell, cost) for i, (_, _, sell, cost) in enumerate(JOB_ROLES)}
    closing = today - timedelta(days=14)  # older weeks are approved; the last two wait for a decision

    # projects: ten a month, each one to four months long, on an agreement of its client
    agreements = defaultdict(list)
    for a in plan.agreements:
        agreements[a[1]].append(a)
    projects: list[tuple[Project, list[Person], tuple[uuid.UUID, uuid.UUID, str, date]]] = []
    numbers: dict[int, int] = defaultdict(int)
    for month in _months(start, today):
        for _ in range(PROJECTS_A_MONTH):
            company = rng.choice([c for c in plan.company_ids if agreements[c]])
            agreement = rng.choice(agreements[company])
            begins = max(month + timedelta(days=rng.randrange(28)), agreement[3])
            ends = begins + timedelta(days=rng.randrange(30, 120))
            numbers[begins.year] += 1
            done = ends < today
            team = rng.randrange(len(TEAMS))
            crew = rng.sample(by_team[team], 4) + rng.sample(workers, 2)
            pm = rng.choice(pms)
            project = Project(
                id=ids.uuid7(), number=f"PJ-{begins.year}-{numbers[begins.year]:04d}",
                name=f"{TEAMS[team][0]} work {numbers[begins.year]} ({begins:%b %Y})", company_id=company,
                agreement_id=agreement[0], billable=True, manager_id=pm.membership.id, owning_unit_id=plan.teams[team],
                start_date=begins, due_date=ends, status="closed" if done else "active",
                created_by_id=pm.membership.id,
                closed_at=datetime.combine(ends, datetime.min.time(), UTC) if done else None,
            )  # fmt: skip
            bulk.add(project)
            projects.append((project, [*crew, pm], agreement))
            for r in {c.job_role for c in crew}:
                bulk.add(BudgetLine(project_id=project.id, job_role_id=plan.job_roles[r],
                                    minutes=rng.randrange(40, 200) * 60))  # fmt: skip
            for c in {c.membership.id for c in [*crew, pm]}:
                bulk.add(ProjectMember(project_id=project.id, membership_id=c))
    bulk.save("Project", "BudgetLine", "ProjectMember")
    log(f"projects: {len(projects)}")

    # tasks: assigned to the crew, done when the project is
    tasks_of: dict[uuid.UUID, list[tuple[uuid.UUID, Person]]] = defaultdict(list)
    n_tasks = 0
    for project, crew, _ in projects:
        for k in range(rng.randrange(*TASKS_PER_PROJECT)):
            who = crew[k % (len(crew) - 1)]  # not the manager
            status = "done" if project.status == "closed" else rng.choice(("to_do", "in_progress", "in_review", "done"))
            task = Task(
                id=ids.uuid7(), project_id=project.id, title=f"Task {k + 1} of {project.number}",
                assignee_id=who.membership.id, job_role_id=plan.job_roles[who.job_role],
                start_date=project.start_date, due_date=project.due_date, estimate_minutes=rng.randrange(2, 16) * 60,
                status=status, position=k, created_by_id=project.manager_id, assigned_by_id=project.manager_id,
                completed_at=datetime.combine(project.due_date, datetime.min.time(), UTC) if status == "done" else None,
            )  # fmt: skip
            bulk.add(task)
            tasks_of[project.id].append((task.id, who))
            n_tasks += 1
        if len(bulk.rows["Task"]) >= BATCH:
            bulk.save("Task")
    bulk.save("Task")
    log(f"tasks: {n_tasks}")

    # time: each working day, two or three entries on the person's tasks in projects running that day
    running: dict[uuid.UUID, list[tuple[Project, uuid.UUID]]] = defaultdict(list)  # person -> (project, task)
    for project, _, _ in projects:
        for task_id, who in tasks_of[project.id]:
            running[who.membership.id].append((project, task_id))
    agreement_of = {project.id: agreement for project, _, agreement in projects}
    tm_lines: dict[tuple[uuid.UUID, date, uuid.UUID, int], uuid.UUID] = {}  # (agreement, month, project, role)
    tm_minutes: dict[uuid.UUID, int] = defaultdict(int)
    tm_meta: dict[uuid.UUID, tuple[uuid.UUID, date, uuid.UUID, int, int]] = {}
    this_month = today.replace(day=1)
    n_entries = n_sheets = 0
    for w in workers:
        mine = running[w.membership.id]
        week = _week_start(start)
        while week <= today:
            sheet_status = "approved" if week + timedelta(days=6) < closing else "submitted"
            if week == _week_start(today):
                sheet_status = "open"
            sheet = Timesheet(id=ids.uuid7(), membership_id=w.membership.id, week_start=week, status=sheet_status,
                              submitted_at=None if sheet_status == "open" else datetime.combine(
                                  week + timedelta(days=5), datetime.min.time(), UTC),
                              decided_by_id=owner if sheet_status == "approved" else None,
                              decided_at=datetime.combine(week + timedelta(days=8), datetime.min.time(), UTC)
                              if sheet_status == "approved" else None)  # fmt: skip
            logged = False
            for d in range(7):
                day = week + timedelta(days=d)
                if day >= today or not _working(day):
                    continue
                choices = [(p, t) for p, t in mine if p.start_date <= day <= p.due_date]
                if not choices:
                    continue
                # one entry per task and day (resourcing_entry_day)
                for project, task_id in rng.sample(choices, min(len(choices), rng.choice((2, 2, 3)))):
                    sell, cost = rates[w.job_role]
                    minutes = rng.randrange(4, 13) * 15
                    ref = None
                    agreement = agreement_of[project.id]
                    if agreement[2] == "tm" and sheet_status == "approved" and day < this_month:
                        key = (agreement[0], day.replace(day=1), project.id, w.job_role)
                        ref = tm_lines.setdefault(key, ids.uuid7())
                        tm_minutes[ref] += minutes
                        tm_meta[ref] = (agreement[0], day.replace(day=1), project.id, w.job_role, sell)
                    bulk.add(TimeEntry(
                        timesheet_id=sheet.id, membership_id=w.membership.id, task_id=task_id, project_id=project.id,
                        date=day, minutes=minutes, billable=True, job_role_id=plan.job_roles[w.job_role],
                        sell_currency="EGP", sell_minor_per_hour=sell, cost_minor_per_hour=cost, billed_ref=ref,
                        created_by_id=w.membership.id,
                    ))  # fmt: skip
                    logged = True
                    n_entries += 1
            if logged or sheet_status == "open":
                bulk.add(sheet)
                n_sheets += 1
            week += timedelta(days=7)
        if len(bulk.rows["TimeEntry"]) >= BATCH * 4:
            bulk.save("Timesheet", "TimeEntry")
    bulk.save("Timesheet", "TimeEntry")
    log(f"timesheets: {n_sheets}, time entries: {n_entries}")

    # invoices: what each agreement billed each month before this one, issued on the month's last day
    from contexts.billing.domain.periods import periods
    from contexts.commercial.models import Agreement
    from contexts.crm.models import Company
    from contexts.finance.infrastructure.models import LegalEntity

    entity = LegalEntity.objects.get(id=plan.entity)
    names = {c.id: c for c in Company.objects.filter(id__in=plan.company_ids)}
    lines_by: dict[tuple[uuid.UUID, date], list[dict[str, Any]]] = defaultdict(list)
    for ref, minutes in tm_minutes.items():
        agreement_id, month, project_id, role, sell = tm_meta[ref]
        hours = (Decimal(minutes) / 60).quantize(Decimal("0.01"))
        lines_by[(agreement_id, month)].append({"kind": "time", "source_ref": ref, "project_id": project_id,
                                               "quantity": hours, "unit_price_minor": sell, "unit": "hour",
                                               "text": f"{JOB_ROLES[role][0]} hours"})  # fmt: skip
    fees = {a.id: a for a in Agreement.objects.filter(id__in=[a[0] for a in plan.agreements])}
    from contexts.commercial.models import AgreementVersion

    versions = {v.agreement_id: v for v in AgreementVersion.objects.filter(agreement_id__in=fees)}
    for agreement_id, _, kind, begins in plan.agreements:
        if kind == "retainer":
            fee = versions[agreement_id].retainer_fee_minor or 0
            for p in periods(begins, None, this_month - timedelta(days=1)):
                if p.end < this_month:
                    lines_by[(agreement_id, p.start.replace(day=1))].append({
                        "kind": "retainer", "source_ref": ids.uuid7(), "period_key": f"fee:{agreement_id}:{p.start}",
                        "period_start": p.start, "period_end": p.end, "quantity": p.portion, "unit": "month",
                        "unit_price_minor": fee, "text": f"Monthly fee {p.start:%b %Y}",
                    })  # fmt: skip
        if kind == "fixed":
            for item in BillingItem.objects.filter(version__agreement_id=agreement_id, due_date__lt=this_month):
                ref = ids.uuid7()
                BillingItem.objects.filter(id=item.id).update(billed_ref=ref)
                lines_by[(agreement_id, item.due_date.replace(day=1))].append({
                    "kind": "schedule", "source_ref": ref, "quantity": Decimal(1), "unit": "item",
                    "unit_price_minor": item.amount_minor, "text": item.description, "included": True,
                })  # fmt: skip
    company_of = {a[0]: a[1] for a in plan.agreements}
    paid_before = today - timedelta(days=45)
    n_invoices = 0
    numbers_of: dict[uuid.UUID, str] = {}
    for (agreement_id, month), lines in sorted(lines_by.items(), key=lambda x: x[0][1]):
        issued = (month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        client = names[company_of[agreement_id]]
        invoice = Invoice(
            id=ids.uuid7(), legal_entity_id=plan.entity,
            company_id=client.id, agreement_id=agreement_id, currency="EGP", status="draft", issue_date=issued,
            due_date=issued + timedelta(days=30), base_currency="EGP", fx_rate=Decimal(1), fx_source="same",
            fx_date=issued, edited_by_id=owner, issued_by_id=owner,
            issued_at=datetime.combine(issued, datetime.min.time(), UTC), created_by_id=owner,
            parties={"seller": {"name_en": entity.name_en, "name_ar": entity.name_ar, "address": entity.address,
                                "tax_id": entity.tax_registration, "country": entity.country},
                     "buyer": {"name_en": client.name_en, "name_ar": client.name_ar, "tax_id": client.tax_id}},
        )  # fmt: skip
        net = tax = 0
        for i, line in enumerate(lines):
            gross = int((line["quantity"] * line["unit_price_minor"]).to_integral_value())
            if line.get("included"):  # schedule amounts include the tax
                line_net = gross * 10_000 // 11_400
                line_tax = gross - line_net
            else:
                line_net, line_tax = gross, gross * 1400 // 10_000
            net, tax = net + line_net, tax + line_tax
            bulk.add(InvoiceLine(
                invoice_id=invoice.id, position=i, kind=line["kind"], source_ref=line["source_ref"],
                period_key=line.get("period_key", ""), project_id=line.get("project_id"),
                period_start=line.get("period_start"), period_end=line.get("period_end"),
                description_en=line["text"], description_ar=line["text"], unit=line["unit"],
                quantity=line["quantity"], unit_price_minor=line["unit_price_minor"],
                tax_included=bool(line.get("included")), tax_code_id=plan.vat, tax_bp=1400,
                net_minor=line_net, tax_minor=line_tax, total_minor=line_net + line_tax,
            ))  # fmt: skip
        numbers_of[invoice.id] = finance.next_number(plan.entity, SERIES, issued)  # gap-free, in issue order
        invoice.net_minor, invoice.tax_minor, invoice.total_minor = net, tax, net + tax
        invoice.base_total_minor = invoice.total_minor
        bulk.add(invoice)
        n_invoices += 1
        if issued < paid_before and rng.random() < 0.95:  # most invoices older than 45 days are paid
            received = issued + timedelta(days=rng.randrange(10, 40))
            payment = Payment(id=ids.uuid7(), legal_entity_id=plan.entity, company_id=client.id, currency="EGP",
                              amount_minor=invoice.total_minor, received_on=received, method="transfer",
                              reference=f"TRX-{numbers_of[invoice.id]}", created_by_id=owner)  # fmt: skip
            bulk.add(payment)
            bulk.add(Allocation(payment_id=payment.id, invoice_id=invoice.id, amount_minor=invoice.total_minor))
    # drafts with their lines, then issued: the lines of an issued invoice never change (L-13), and only an issued one
    # has a number (billing_invoice_issued)
    bulk.save("Invoice", "InvoiceLine")
    for invoice_id, number in numbers_of.items():
        Invoice.objects.filter(id=invoice_id).update(status="issued", number=number)
    bulk.save("Payment", "Allocation")
    log(f"invoices: {n_invoices}")

    # expenses: about one a person a month, approved; those the client pays back are billed with the month's invoice
    for w in workers:
        for month in _months(start, today - timedelta(days=1)):
            busy = [p for p, _ in running[w.membership.id] if p.start_date <= month + timedelta(days=27)
                    and p.due_date >= month]  # fmt: skip
            if not busy or rng.random() < 0.3:
                continue
            day = min(month + timedelta(days=rng.randrange(28)), today - timedelta(days=1))
            decided = day < closing
            bulk.add(Expense(
                membership_id=w.membership.id, project_id=rng.choice(busy).id, category="travel",
                description="Taxi to the client", spent_on=day, currency="EGP",
                amount_minor=rng.randrange(20, 120) * 1_000, rebill=False, no_receipt_reason="Seeded",
                status="approved" if decided else "submitted", decided_by_id=owner if decided else None,
                decided_at=datetime.combine(day + timedelta(days=3), datetime.min.time(), UTC) if decided else None,
            ))  # fmt: skip
    bulk.save("Expense")

    # bookings: the next eight weeks of everyone on a running project
    week = _week_start(today)
    for w in workers:
        live = [p for p, _ in running[w.membership.id] if p.status == "active"]
        for k in range(8):
            if live:
                bulk.add(Booking(membership_id=w.membership.id, project_id=rng.choice(live).id, confidence="confirmed",
                                 week_start=week + timedelta(days=7 * k), minutes=rng.randrange(16, 33) * 60,
                                 created_by_id=owner))  # fmt: skip
    bulk.save("Booking")

    # what the load tests act on: each person's open tasks in running projects, each manager's running projects
    for project, _, _ in projects:
        if project.status != "active" or not project.start_date <= today <= project.due_date:
            continue
        plan.acts[str(project.manager_id)]["projects"].append(str(project.id))
        for task_id, who in tasks_of[project.id]:
            plan.acts[str(who.membership.id)]["tasks"].append(str(task_id))
    plan.ids = {
        "projects": [str(p.id) for p, _, _ in projects if p.status == "active"],
        "companies": [str(c) for c in plan.company_ids],
        "invoices": [str(i) for i in numbers_of],
    }
    return {"projects": len(projects), "tasks": n_tasks, "timesheets": n_sheets, "time_entries": n_entries,
            "invoices": n_invoices}  # fmt: skip


class Command(BaseCommand):
    help = "Drop, recreate, migrate and seed the performance database (development only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--out", required=True, help="where to write the people and credentials (JSON)")

    def handle(self, *args: Any, **options: Any) -> None:
        from django.conf import settings

        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith("_perf"):
            raise CommandError(f"refusing to reset {name!r}: set NS_DB_NAME to a database ending in _perf")
        began = stopwatch.monotonic()

        def log(text: str) -> None:
            self.stdout.write(f"[{stopwatch.monotonic() - began:6.0f} s] {text}")

        recreate_database(name, bucket=False)
        rng = random.Random(SEED)  # noqa: S311 - test data, not security
        today = clock.now().date()
        start = (today - timedelta(days=365 * YEARS)).replace(day=1)
        atlas, plan = _structure(rng, start)
        log(f"structure: {len(plan.people)} people, {len(plan.company_ids)} clients")
        with tenant_context(atlas.id):
            _agreements(plan, rng, start, today)
            log(f"agreements: {len(plan.agreements)}")
            with transaction.atomic():
                counts = _history(plan, rng, start, today, log)
            from contexts.analytics.application import refresh

            took = stopwatch.monotonic()
            refresh.refresh(today)
            log(f"analytics built in {stopwatch.monotonic() - took:.1f} s")
            from contexts.ai.application import assistant

            assistant.save_settings(  # PT-4: Atlas floods the assistant, until its monthly cap
                load_actor(plan.owner, mfa_enabled=True),
                enabled=True,
                provider="local",
                monthly_questions=AI_CAP,
                accept_disclosure=True,
            )
        hashed = make_password(PASSWORD)
        studios = perf_tenants.billing_studios(hashed, TOTP_SECRET, today, log)
        team = perf_tenants.small_studios(
            hashed, today, log, label="team", count=perf_tenants.TEAM_STUDIOS, size=perf_tenants.TEAM_SIZE
        )
        quiet = perf_tenants.small_studios(
            hashed, today, log, label="quiet", count=perf_tenants.QUIET_STUDIOS, size=perf_tenants.QUIET_SIZE
        )
        Path(options["out"]).write_text(json.dumps({
            "password": PASSWORD, "totp_secret": TOTP_SECRET, "organization": str(atlas.id),
            "counts": counts, "ids": plan.ids,
            "people": [{"email": p.email, "role": p.role, "membership": str(p.membership.id), "totp": p.totp,
                        "tasks": plan.acts[str(p.membership.id)]["tasks"],
                        "projects": plan.acts[str(p.membership.id)]["projects"]}
                       for p in plan.people] + [
                {"email": s.finance_email, "role": "finance_manager", "membership": str(s.finance_membership),
                 "totp": True, "tasks": [], "projects": [], "organization": str(s.organization)}
                for s in studios],
            # PT-2: each studio's finance manager runs and issues the month's invoices
            "billing": [{"organization": str(s.organization), "legal_entity": str(s.legal_entity),
                         "email": s.finance_email, "agreements": s.agreements} for s in studios],
            # PT-3: the staff who submit last week (sessions from perf_sessions, not signin.py)
            "team": team,
            # PT-4: one person of every small organization (sessions from perf_sessions too)
            "quiet": [
                *({**t, "group": "quiet"} for t in {t["organization"]: t for t in reversed(team)}.values()),
                *({**q, "group": "quiet"} for q in {q["organization"]: q for q in reversed(quiet)}.values()),
                *({"email": s.staff_email, "membership": str(s.staff_membership), "organization": str(s.organization),
                   "week_start": team[0]["week_start"], "group": "quiet"} for s in studios),
            ],
        }, indent=2))  # fmt: skip
        log(f"wrote {options['out']}")
