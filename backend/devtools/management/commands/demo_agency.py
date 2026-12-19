"""A demo agency that has used Northstar for three months (development only; `make demo`).

Horus Creative, a Cairo agency of 26 people holding every role, went live on Northstar thirteen weeks before the day
this runs. Its history is replayed day by day through the use cases the API calls, with the clock set to each moment,
so every record, approval, audit entry and notification carries the day it happened on:

- the set-up week: structure, people, catalogue and rates, templates, and the three clients Horus brought along;
- every working day: time on the tasks people were given, finished work reviewed, posts and films sent to the
  clients' portal and approved there, sales calls, leads and deals moving through the pipeline, payments received;
- every week: timesheets handed in on Thursday and approved on Sunday (one sent back once);
- every month: the retainers' content planned, and the invoice run issued (one invoice left overdue);
- now and then: leave, expenses, a discounted proposal, two deals won, one lost, a change order, the schedule ahead.

Refuses to run unless the database name ends in "_demo". Writes the sign-in details to --out.
"""

import json
import random
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test.utils import override_settings

from contexts.iam.catalogue import ROLES
from contexts.iam.models import Identity, Membership, MembershipRole, RoleTemplate
from contexts.iam.policy import Actor, load_actor
from contexts.iam.services import bootstrap_organization
from kernel import clock
from kernel.tenancy import tenant_context

from .e2e_reset import PASSWORD, identity, recreate_database

CAIRO = ZoneInfo("Africa/Cairo")
WEEKS = 13  # about three months

# (key, name, e-mail, role, unit, position, seniority, joined, hours a day on project tasks)
PEOPLE = [
    ("owner", "Karim Mansour", "karim", "owner", None, "Managing director", "Senior", "2015-03-01", 0),
    ("admin", "Dina Farouk", "dina", "agency_admin", None, "Office manager", "Senior", "2017-09-01", 0),
    ("exec", "Hesham Aly", "hesham", "executive", None, "Strategy director", "Senior", "2016-01-10", 0),
    ("ops", "Rania Samir", "rania", "operations_manager", "client_services", "Operations manager", "Senior",
     "2018-02-01", 0),
    ("sales_dir", "Tarek Nabil", "tarek", "sales_director", "sales", "Sales director", "Senior", "2019-05-12", 0),
    ("sales_mgr", "Yasmin Adel", "yasmin", "sales_manager", "smb", "Sales manager", "Senior", "2020-08-01", 0),
    ("sales_tl", "Mostafa Hamdy", "mostafa", "sales_team_lead", "enterprise", "Sales team leader", "Mid-level",
     "2021-03-15", 0),
    ("rep1", "Nour El-Din Saad", "nour", "sales_rep", "enterprise", "Account executive", "Mid-level", "2022-06-01", 0),
    ("rep2", "Laila Mahmoud", "laila", "sales_rep", "smb", "Account executive", "Junior", "2024-01-14", 0),
    ("am1", "Heba Fathy", "heba", "account_manager", "accounts", "Account manager", "Senior", "2019-10-01", 0),
    ("am2", "Amr Gamal", "amr", "account_manager", "accounts", "Account manager", "Mid-level", "2022-02-20", 0),
    ("pm1", "Sherif Mounir", "sherif", "project_manager", "delivery", "Project manager", "Senior", "2018-11-04", 2),
    ("pm2", "Mariam Saeed", "mariam", "project_manager", "delivery", "Project manager", "Mid-level", "2023-04-02", 2),
    ("head", "Ahmed Ragab", "ahmed", "department_head", "creative", "Creative director", "Senior", "2016-06-01", 3),
    ("design_lead", "Mai Hassan", "mai", "team_lead", "design", "Art director", "Senior", "2019-01-06", 6),
    ("video_lead", "Khaled Ibrahim", "khaled", "team_lead", "video", "Head of video", "Senior", "2020-03-01", 6),
    ("designer1", "Omar Sherif", "omar", "team_member", "design", "Designer", "Mid-level", "2022-09-01", 7),
    ("designer2", "Salma Youssef", "salma", "team_member", "design", "Designer", "Junior", "2024-07-01", 7),
    ("designer3", "Fady Nagy", "fady", "team_member", "design", "Designer", "Mid-level", "2021-11-14", 7),
    ("editor1", "Hana Mostafa", "hana", "team_member", "video", "Video editor", "Mid-level", "2022-05-08", 7),
    ("editor2", "Bassem Adel", "bassem", "team_member", "video", "Video editor", "Junior", "2025-02-02", 7),
    ("writer", "Reem Kamal", "reem", "team_member", "content", "Copywriter", "Mid-level", "2021-04-18", 7),
    ("finance_mgr", "Samia Lotfy", "samia", "finance_manager", "finance", "Finance manager", "Senior", "2017-02-01",
     0),
    ("finance", "Walid Shawky", "walid", "finance_staff", "finance", "Accountant", "Mid-level", "2023-09-03", 0),
    ("hr", "Noha Zaki", "noha", "hr_manager", "people", "HR manager", "Senior", "2018-07-01", 0),
    ("freelancer", "Youssef Ezz", "youssef", "contractor", "video", "Motion designer", "Mid-level", "2026-11-01", 0),
]  # fmt: skip
HOURS = {key: h for key, *_, h in PEOPLE}

# (key, English, Arabic, lifecycle, industry, account manager, sales owner, contacts); others arrive as leads
CLIENTS = [
    ("cleopatra", "Cleopatra Cosmetics", "كليوباترا لمستحضرات التجميل", "client", "Beauty", "am1", "rep1",
     [("Nadine Fouad", "Marketing manager"), ("Hossam Reda", "Brand executive")]),
    ("paynile", "PayNile", "باي نايل", "client", "Financial technology", "am2", "rep1",
     [("Sara Wahba", "Head of growth")]),
    ("luxor", "Luxor Hotels", "فنادق الأقصر", "client", "Hospitality", "am1", "rep2",
     [("Mohamed Anwar", "Digital manager")]),
    ("redsea", "Red Sea Diving", "البحر الأحمر للغوص", "prospect", "Tourism", None, "rep2",
     [("Ali Hegazy", "Owner")]),
]  # fmt: skip
PORTAL_USERS = {
    "cleopatra": ("Nadine Fouad", "nadine@cleopatra.example"),
    "paynile": ("Sara Wahba", "sara@paynile.example"),
    "mansoura": ("Ingy Salah", "ingy@mansoura.example"),
}  # fmt: skip
# Leads over the three months: (week, weekday, name, company, contact, e-mail, value in EGP, owner, what follows)
LEADS = [
    (0, 1, "Winter campaign enquiry", "Mansoura Dairy", "Ingy Salah", "ingy@mansoura.example", 900_000, "rep1",
     ["contacted", "qualified", "converted"]),
    (1, 2, "Website refresh", "Nile Bakeries", "Omar Lotfy", "omar@nilebakeries.example", 150_000, "rep2",
     ["contacted", "disqualified"]),
    (2, 0, "Brand film", "El Gouna Water", "Tamer Lotfy", "tamer@gouna.example", 1_300_000, "rep2",
     ["contacted", "qualified", "converted"]),
    (3, 3, "Social media audit", "Sinai Tours", "Mona Galal", "mona@sinaitours.example", 60_000, "rep2",
     ["contacted", "disqualified"]),
    (4, 1, "Launch of a new compound", "Giza Developments", "Rasha Ezzat", "rasha@giza.example", 2_400_000,
     "sales_tl", ["contacted", "qualified", "converted"]),
    (5, 2, "Employer branding", "Cairo Steel", "Adel Fahmy", "adel@cairosteel.example", 300_000, "rep1",
     ["contacted", "qualified"]),
    (6, 0, "Ramadan TV spot", "Tanta Sweets", "Hoda Morsy", "hoda@tantasweets.example", 700_000, "rep1",
     ["contacted"]),
    (7, 4, "App onboarding videos", "Delta Pay", "Karim Sobhy", "karim@deltapay.example", 450_000, "rep2",
     ["contacted", "qualified"]),
    (8, 2, "طلب حملة على إنستجرام", "عطور الشرق", "سارة يوسف", "sara@eastperfume.example", 120_000, "rep2",
     ["contacted"]),
    (9, 1, "Trade fair stand design", "Alexandria Logistics", "Yehia Badr", "yehia@alexlog.example", 500_000,
     "sales_tl", ["contacted", "qualified"]),
    (10, 3, "Product photography", "Fayoum Olive Oil", "Nermeen Adly", "nermeen@fayoumoil.example", 80_000, "rep1",
     []),
    (11, 0, "Annual report design", "Suez Ports", "Sameh Kamel", "sameh@suezports.example", 250_000, "sales_tl",
     ["contacted"]),
    (12, 1, "Hotel opening campaign", "Aswan Nile Lodge", "Dalia Ramzy", "dalia@aswanlodge.example", 600_000, "rep2",
     []),
]  # fmt: skip
LEAVE = [  # (week, weekday, person, type, working days, decision, reason)
    (2, 1, "designer1", "annual", 2, "approve", "Family wedding in Alexandria"),
    (3, 3, "editor1", "sick", 1, "approve", ""),
    (5, 0, "rep2", "casual", 1, "approve", "Car service"),
    (6, 1, "design_lead", "annual", 3, "approve", "Short trip to Dahab"),
    (8, 2, "writer", "annual", 2, "approve", "Moving house"),
    (9, 0, "editor2", "annual", 3, "reject", "Year-end visit home"),
    (11, 1, "am2", "annual", 2, "approve", "Family visit"),
    (13, 1, "rep2", "annual", 3, "", "Winter holiday"),  # next week: still waiting for a decision
]  # fmt: skip
EXPENSES = [  # (week, weekday, person, description, category, amount, project, decision)
    (0, 3, "pm1", "Courier for Cleopatra samples", "travel", 18_000, "cleopatra", "approve"),
    (2, 2, "video_lead", "Stock music licence", "software", 145_000, "paynile", "approve"),
    (3, 4, "am1", "Client lunch at the Luxor briefing", "meals", 96_000, "luxor", "approve"),
    (4, 1, "editor1", "Hard drive for raw footage", "production", 320_000, "paynile", "approve"),
    (5, 3, "pm1", "Printing mock-ups", "production", 74_000, "mansoura", "approve"),
    (6, 0, "rep1", "Taxi to Mansoura", "travel", 65_000, None, "approve"),
    (7, 2, "designer2", "Font licence", "software", 210_000, "cleopatra", "reject"),
    (8, 4, "video_lead", "Studio rental, one day", "production", 850_000, "gouna", "approve"),
    (10, 1, "video_lead", "Drone permit", "production", 400_000, "gouna", "approve"),
    (11, 3, "pm2", "Props for the shoot", "production", 135_000, "gouna", ""),
    (12, 2, "am2", "Parking at PayNile", "travel", 9_000, "paynile", ""),
]  # fmt: skip
AGENCY: list[uuid.UUID] = []  # the organization being replayed


def at(day: date, hour: int = 10, minute: int = 0) -> datetime:
    return datetime.combine(day, clock_time(hour, minute), CAIRO).astimezone(UTC)


@contextmanager
def moment(day: date, hour: int = 10, minute: int = 0) -> Iterator[None]:
    with clock.use_clock(clock.FrozenClock(at(day, hour, minute))):
        yield


def relay() -> None:
    """Hand the events committed so far to their handlers, as the relay and the worker would, at the current time."""
    from kernel.events import dispatch_event
    from kernel.outbox import relay_batch

    def publish(m: Any) -> None:
        dispatch_event({"id": str(m.id), "organization_id": str(m.organization_id), "event_type": m.event_type,
                        "payload": dict(m.payload), "occurred_at": m.occurred_at.isoformat()})  # fmt: skip

    while relay_batch(publish, limit=200):
        pass


@contextmanager
def act(day: date, hour: int = 10, minute: int = 0) -> Iterator[None]:
    """One step of the story: at that moment, in its own tenant transaction; its events are relayed after it."""
    with moment(day, hour, minute):
        with tenant_context(AGENCY[0]):
            yield
        relay()


@dataclass
class Work:
    """A task someone works on between two days; time is logged on it every working day in between."""

    task_id: uuid.UUID
    project: str
    who: str
    start: date
    end: date
    deliverable: dict[str, Any] | None = None  # created and submitted when the work is handed in
    started: bool = False
    handed_in: date | None = None
    done: bool = False


@dataclass
class Agency:
    start: date  # the go-live Sunday
    end: date  # the last working day replayed
    members: dict[str, Membership] = field(default_factory=dict)
    units: dict[str, uuid.UUID] = field(default_factory=dict)
    ids: dict[str, Any] = field(default_factory=dict)
    clients: dict[str, uuid.UUID] = field(default_factory=dict)
    projects: dict[str, uuid.UUID] = field(default_factory=dict)
    agreements: dict[str, uuid.UUID] = field(default_factory=dict)
    portal: dict[str, Membership] = field(default_factory=dict)
    work: list[Work] = field(default_factory=list)
    leave: dict[str, list[tuple[date, date]]] = field(default_factory=dict)
    leads: dict[str, tuple[uuid.UUID, str, list[str], date]] = field(default_factory=dict)
    converted: dict[str, uuid.UUID] = field(default_factory=dict)
    invoices: list[tuple[uuid.UUID, uuid.UUID, int, date]] = field(default_factory=list)
    rng: random.Random = field(default_factory=lambda: random.Random(2026))  # noqa: S311 - demo data

    def actor(self, key: str) -> Actor:
        return load_actor(self.members.get(key) or self.portal[key])

    def mid(self, key: str) -> uuid.UUID:
        return self.members[key].id


def settle(a: Agency, request_type: str, subject_id: uuid.UUID, decision: str = "approve", comment: str = "",
           prefer: tuple[str, ...] = ()) -> None:  # fmt: skip
    """Decide a request as the people it waits for would: the first of `prefer`, else anyone, who may decide it."""
    from contexts.approvals.application import engine
    from contexts.approvals.models import ApprovalRequest, ApprovalStep

    for _ in range(5):  # one decision per step of the chain
        request = ApprovalRequest.objects.filter(request_type=request_type, subject_id=subject_id,
                                                 status="pending").first()  # fmt: skip
        if request is None:
            return
        step = ApprovalStep.objects.get(request=request, position=request.current_step)
        for key in dict.fromkeys((*prefer, *a.members)):
            who = a.actor(key)
            if engine._eligible(who, request, step):  # the inbox's own check
                engine.decide(who, request.id, decision=decision, comment=comment)
                break
        else:
            raise CommandError(f"nobody can decide {request_type} {subject_id}")
        if decision != "approve":
            return


def manager_of(project_key: str) -> str:
    return "pm1" if project_key in ("cleopatra", "luxor", "mansoura") else "pm2"


# the set-up week --------------------------------------------------------------------------------------------------


def member(person: Identity, role: str) -> Membership:
    membership = Membership.objects.create(identity=person, type=ROLES[role].member_type)
    MembershipRole.objects.create(membership=membership, template=RoleTemplate.objects.get(key=role))
    return membership


def set_up_people(a: Agency, owner: Membership) -> None:
    from contexts.org.application import commands as org
    from contexts.people.application import profiles, taxonomy
    from contexts.people.models import EmployeeProfile

    a.members["owner"] = owner
    Identity.objects.filter(id=owner.identity_id).update(name="Karim Mansour")
    for key, name, local, role, *_ in PEOPLE[1:]:
        person = identity(f"{local}@horus.example")
        Identity.objects.filter(id=person.id).update(name=name)
        a.members[key] = member(person, role)
    admin = a.actor("admin")

    def unit(key: str, kind: str, en: str, ar: str, parent: str | None, function: str = "") -> None:
        a.units[key] = org.create_unit(admin, kind=kind, name_en=en, name_ar=ar,
                                       parent_id=a.units[parent] if parent else None, function=function).id  # fmt: skip

    unit("sales", "department", "Sales", "المبيعات", None, "sales")
    unit("enterprise", "team", "Enterprise", "الشركات الكبرى", "sales")
    unit("smb", "team", "Growth accounts", "الشركات الناشئة", "sales")
    unit("client_services", "department", "Client services", "خدمة العملاء", None)
    unit("accounts", "team", "Accounts", "إدارة الحسابات", "client_services")
    unit("delivery", "team", "Delivery", "إدارة المشروعات", "client_services")
    unit("creative", "department", "Creative", "الإبداع", None)
    unit("design", "team", "Design", "التصميم", "creative")
    unit("video", "team", "Video", "الفيديو", "creative")
    unit("content", "team", "Content", "المحتوى", "creative")
    unit("finance", "department", "Finance", "المالية", None)
    unit("people", "department", "People", "الموارد البشرية", None)
    for key, _, _, role, unit_key, *_ in PEOPLE:
        if unit_key and role != "contractor":  # a contractor is not placed in the structure
            org.place_member(admin, a.units[unit_key], a.mid(key), "follow")
    for unit_key, leader in (("sales", "sales_dir"), ("enterprise", "sales_tl"), ("smb", "sales_mgr"),
                             ("client_services", "ops"), ("creative", "head"), ("design", "design_lead"),
                             ("video", "video_lead"), ("finance", "finance_mgr"), ("people", "hr")):  # fmt: skip
        org.appoint_leader(admin, a.units[unit_key], a.mid(leader))

    hr = a.actor("hr")
    levels = {
        en: taxonomy.save_seniority(hr, None, {"name_en": en, "name_ar": ar, "rank": rank}).id
        for en, ar, rank in (("Junior", "مبتدئ", 1), ("Mid-level", "متوسط", 2), ("Senior", "أول", 3))
    }  # fmt: skip
    positions: dict[str, uuid.UUID] = {}
    profiles.ensure_profiles()
    managers = {"design": "design_lead", "video": "video_lead", "content": "head", "enterprise": "sales_tl",
                "smb": "sales_mgr", "accounts": "ops", "delivery": "ops", "finance": "finance_mgr",
                "creative": "owner", "sales": "owner", "client_services": "owner", "people": "owner"}  # fmt: skip
    for number, (key, _, _, role, unit_key, position, level, joined, _) in enumerate(PEOPLE, 1):
        if position not in positions:
            positions[position] = taxonomy.save_position(hr, None, {"name_en": position}).id
        manager = managers.get(unit_key or "")
        contractor = role == "contractor"
        EmployeeProfile.objects.filter(membership_id=a.mid(key)).update(
            employee_number=f"HC-{number:04d}", position_id=positions[position], seniority_id=levels[level],
            manager_id=a.mid(manager) if manager and manager != key else None, start_date=date.fromisoformat(joined),
            employment_type="contractor" if contractor else "full_time", capacity_percent=60 if contractor else 100,
            work_mode="remote" if contractor else ("hybrid" if key.startswith("designer") else "office"),
        )  # fmt: skip


def set_up_catalogue(a: Agency) -> None:
    from contexts.commercial.application import catalogue
    from contexts.finance.application import setup as finance
    from contexts.people.application import leave

    owner = a.actor("owner")
    entity = finance.save_entity(owner, None, {
        "name_en": "Horus Creative LLC", "name_ar": "حورس كرييتف ش.ذ.م.م", "country": "EG", "base_currency": "EGP",
        "prefix": "HC", "tax_registration": "512-338-904", "address": "27 Road 9, Maadi, Cairo",
    })  # fmt: skip
    vat = finance.save_tax_code(owner, None, {
        "legal_entity_id": str(entity.id), "code": "VAT14", "name_en": "VAT 14%",
        "name_ar": "ضريبة القيمة المضافة ١٤٪", "rates": [{"rate_bp": 1400, "valid_from": "2017-07-01"}],
    })  # fmt: skip
    roles = {}
    for en, ar, cost in (("Designer", "مصمم", 38_000), ("Video editor", "محرر فيديو", 45_000),
                         ("Copywriter", "كاتب محتوى", 32_000), ("Art director", "مدير فني", 65_000),
                         ("Project manager", "مدير مشروع", 50_000)):  # fmt: skip
        roles[en] = catalogue.save_job_role(owner, None, {"name_en": en, "name_ar": ar}).id
        catalogue.save_cost_rate(owner, {"job_role_id": str(roles[en]), "currency": "EGP", "cost_minor": cost,
                                         "valid_from": "2026-01-01"})  # fmt: skip

    def service(en: str, ar: str, unit: str, category: str, effort: list[tuple[str, int]]) -> uuid.UUID:
        return catalogue.save_service(owner, None, {
            "name_en": en, "name_ar": ar, "unit": unit, "category": category,
            "effort": [{"job_role_id": str(roles[r]), "minutes_per_unit": m} for r, m in effort],
        }).id  # fmt: skip

    services = {
        "post": service("Social media design", "تصميم منشورات التواصل", "deliverable", "Social",
                        [("Designer", 150), ("Copywriter", 30)]),
        "video": service("Video production", "إنتاج فيديو", "day", "Video", [("Video editor", 480)]),
        "copy": service("Copywriting", "كتابة المحتوى", "hour", "Content", [("Copywriter", 60)]),
        "strategy": service("Campaign strategy", "استراتيجية الحملات", "hour", "Strategy", [("Art director", 60)]),
        "design_hour": service("Design hours", "ساعات تصميم", "hour", "Design", [("Designer", 60)]),
    }  # fmt: skip
    prices = {"post": 350_000, "video": 2_500_000, "copy": 90_000, "strategy": 180_000, "design_hour": 120_000}
    catalogue.save_rate_card(owner, None, {
        "name": "Standard 2026", "currency": "EGP", "valid_from": "2026-01-01",
        "lines": [{"service_id": str(services[k]), "price_minor": p} for k, p in prices.items()],
    })  # fmt: skip
    leave.ensure_defaults()
    a.ids.update(entity=entity.id, vat=str(vat.id), roles=roles, services=services)


def set_up_delivery(a: Agency) -> None:
    from contexts.delivery.application import deliverables, projects

    ops = a.actor("ops")
    roles = {k: str(v) for k, v in a.ids["roles"].items()}
    template = projects.save_template(ops, None, {
        "name_en": "Integrated campaign", "name_ar": "حملة متكاملة",
        "phases": [
            {"name_en": "Plan", "name_ar": "التخطيط", "tasks": [
                {"title_en": "Brief and kickoff", "title_ar": "الموجز واجتماع البدء", "offset_days": 0,
                 "duration_days": 3, "estimate_minutes": 360, "job_role_id": roles["Art director"]},
            ]},
            {"name_en": "Create", "name_ar": "الإبداع", "tasks": [
                {"title_en": "Key visual", "title_ar": "التصميم الرئيسي", "offset_days": 3, "duration_days": 10,
                 "estimate_minutes": 2400, "job_role_id": roles["Art director"]},
                {"title_en": "Campaign copy", "title_ar": "نصوص الحملة", "offset_days": 3, "duration_days": 8,
                 "estimate_minutes": 1200, "job_role_id": roles["Copywriter"]},
            ]},
            {"name_en": "Produce", "name_ar": "الإنتاج", "tasks": [
                {"title_en": "Social adaptations", "title_ar": "مقاسات التواصل الاجتماعي", "offset_days": 13,
                 "duration_days": 12, "estimate_minutes": 2700, "job_role_id": roles["Designer"]},
                {"title_en": "TV spot edit", "title_ar": "مونتاج الإعلان التلفزيوني", "offset_days": 13,
                 "duration_days": 15, "estimate_minutes": 3600, "job_role_id": roles["Video editor"]},
            ]},
        ],
        "milestones": [{"title_en": "Campaign on air", "title_ar": "انطلاق الحملة", "offset_days": 35}],
    })  # fmt: skip
    post = deliverables.save_type(ops, None, {
        "name_en": "Social post set", "name_ar": "مجموعة منشورات",
        "fields": [
            {"key": "caption", "label_en": "Caption", "label_ar": "النص المرافق", "kind": "long_text",
             "required": True},
            {"key": "platform", "label_en": "Platform", "label_ar": "المنصة", "kind": "choice", "required": True,
             "choices": ["Instagram", "TikTok", "Facebook", "LinkedIn"]},
        ],
    })  # fmt: skip
    film = deliverables.save_type(ops, None, {
        "name_en": "Video", "name_ar": "فيديو",
        "fields": [{"key": "length", "label_en": "Length (seconds)", "label_ar": "المدة (ثوانٍ)", "kind": "text",
                    "required": True}],
    })  # fmt: skip
    a.ids.update(template=template.id, post_type=post.id, video_type=film.id)


def set_up_clients(a: Agency) -> None:
    from contexts.crm.application import companies, contacts
    from contexts.portal.infrastructure.models import PortalBrand

    for key, en, ar, lifecycle, industry, am, rep, people in CLIENTS:
        company = companies.create_company(  # the sales director assigns the owner and the account manager
            a.actor("sales_dir"), {"name_en": en, "name_ar": ar, "lifecycle": lifecycle, "industry": industry,
                           "website": f"{key}.example"},
            account_manager_id=a.mid(am) if am else None, owner_id=a.mid(rep),
        )  # fmt: skip
        a.clients[key] = company.id
        for name, title in people:
            contacts.create_contact(a.actor(rep), company.id, {
                "name": name, "job_title": title, "email": f"{name.split()[0].lower()}@{key}.example",
                "preferred_channel": "email",
            })  # fmt: skip
    PortalBrand(accent="#b45309").save(force_insert=True)


def client_user(a: Agency, key: str, inviter: str) -> None:
    """A client's person invited to the portal, who accepted (what the invitation leaves behind)."""
    from contexts.iam.models import Invitation
    from contexts.portal.models import PortalUser

    name, email = PORTAL_USERS[key]
    person = identity(email)
    Identity.objects.filter(id=person.id).update(name=name)
    membership = Membership.objects.create(identity=person, type=Membership.Type.CLIENT)
    MembershipRole.objects.create(membership=membership, template=RoleTemplate.objects.get(key="client_user"))
    invitation = Invitation.objects.create(
        email=email, member_type="client", role_keys=["client_user"], invited_by=a.members[inviter],
        token_hash=uuid.uuid4().hex, expires_at=clock.now() + timedelta(days=7), accepted_at=clock.now(),
        membership=membership,
    )  # fmt: skip
    PortalUser(company_id=a.clients[key], invitation=invitation).save(force_insert=True)
    a.portal[f"client_{key}"] = membership


# commercial --------------------------------------------------------------------------------------------------------


def approve_agreement(a: Agency, key: str, author: str, agreement_id: uuid.UUID, terms: dict[str, Any],
                      split: tuple[date, date] | None = None) -> None:  # fmt: skip
    """Terms set by the author (the fee in two instalments when `split`), approved by the finance manager (SOD-1),
    made active."""
    from contexts.commercial.application import agreements

    author_actor = a.actor(author)
    made = agreements.get_agreement(author_actor, agreement_id)
    made = agreements.update_draft(author_actor, agreement_id, terms, lock=made.lock)
    if split:
        fee = next(v.total_minor for v in made.versions if v.number == made.current_version)
        half = fee // 2
        billing = [{"due_date": split[0].isoformat(), "description": "On signature", "amount_minor": half},
                   {"due_date": split[1].isoformat(), "description": "On delivery",
                    "amount_minor": fee - half}]  # fmt: skip
        made = agreements.update_draft(author_actor, agreement_id, {"billing": billing}, lock=made.lock)
    made = agreements.submit(author_actor, agreement_id, lock=made.lock)
    settle(a, agreements.AGREEMENT_REQUEST, agreement_id, comment="Terms and rates checked.", prefer=("finance_mgr",))
    made = agreements.get_agreement(author_actor, agreement_id)
    agreements.activate(author_actor, agreement_id, lock=made.lock)
    a.agreements[key] = agreement_id


def carried_over_agreements(a: Agency) -> None:
    """The three clients Horus brought to Northstar: their running agreements, entered in the set-up week."""
    from contexts.commercial.application import agreements
    from contexts.crm.application import opportunities

    vat, services = a.ids["vat"], a.ids["services"]
    month_start = a.start.replace(day=1)

    def line(service: str, quantity: int) -> dict[str, Any]:
        return {"service_id": str(services[service]), "quantity": str(quantity), "tax_code_id": vat}

    for key, name, kind, value, author, terms in (
        ("cleopatra", "Social media retainer 2026-27", "retainer", 4_800_000, "am1", {
            "start_date": month_start.isoformat(),
            "end_date": (month_start.replace(year=month_start.year + 1) - timedelta(days=1)).isoformat(),
            "auto_renew": True, "retainer_fee_minor": 4_800_000, "lines": [line("post", 12), line("copy", 8)]}),
        ("paynile", "Content and video retainer", "retainer", 8_500_000, "am2", {
            "start_date": month_start.isoformat(), "retainer_fee_minor": 8_500_000,
            "lines": [line("video", 2), line("post", 8), line("copy", 12)]}),
        ("luxor", "Website care (hourly)", "tm", 3_600_000, "am1", {
            "start_date": month_start.isoformat(), "lines": [line("design_hour", 30)]}),
    ):  # fmt: skip
        deal = opportunities.create_opportunity(
            a.actor(author), {"name": name, "currency": "EGP", "value_minor": value}, company_id=a.clients[key]
        )
        made = agreements.from_opportunity(a.actor(author), deal.id, kind=kind, confirm_won=True)
        approve_agreement(a, key, author, made.id, terms)


def write_proposal(a: Agency, opportunity_id: uuid.UUID, rep: str, lines: list[dict[str, Any]], title: str,
                   discount_bp: int) -> Any:  # fmt: skip
    from contexts.commercial.application import proposals

    rep_actor = a.actor(rep)
    p = proposals.create_proposal(rep_actor, opportunity_id, title=title, valid_days=30)
    lines = [{**line, "discount_bp": discount_bp} for line in lines] if discount_bp else lines
    p = proposals.set_lines(rep_actor, p.id, lines, lock=p.lock)
    p = proposals.update_proposal(rep_actor, p.id, {
        "terms_en": "50% on signature, 50% on delivery. Two rounds of changes included.",
        "terms_ar": "٥٠٪ عند التوقيع و٥٠٪ عند التسليم. تشمل جولتين من التعديلات.",
    }, lock=p.lock)  # fmt: skip
    return proposals.submit(rep_actor, p.id, lock=p.lock)


def stage(a: Agency, opportunity_id: uuid.UUID, who: str, name: str, reason: str = "") -> None:
    from contexts.crm.application import opportunities
    from contexts.crm.application import settings as crm_settings

    stages = {s.name_en: s.id for s in crm_settings.list_pipelines()[0].stages}
    view = opportunities.get_opportunity(a.actor(who), opportunity_id)
    opportunities.move_stage(a.actor(who), opportunity_id, stages[name], expected_version=view.version,
                             confirmed=name in ("Won", "Lost"), lost_reason=reason)  # fmt: skip


# delivery ----------------------------------------------------------------------------------------------------------


def project(a: Agency, key: str, name: str, client: str | None, start: date, due: date | None,
            team: list[tuple[str, str]], *, agreement: bool = False, template: bool = False,
            description: str = "") -> None:  # fmt: skip
    from contexts.delivery.application import projects

    ops = a.actor("ops")
    data: dict[str, Any] = {"name": name, "manager_id": str(a.mid(manager_of(key))), "start_date": start.isoformat(),
                            "description": description}  # fmt: skip
    if client:
        data["company_id"] = str(a.clients[client])
    if agreement:
        data["agreement_id"] = str(a.agreements[key])
    if due:
        data["due_date"] = due.isoformat()
    if template:
        data["template_id"] = str(a.ids["template"])
    made = projects.create_project(ops, data)
    for who, responsibility in team:
        projects.add_member(ops, made.id, a.mid(who), responsibility)
    view = projects.get_project(ops, made.id)
    projects.update_project(ops, made.id, {"status": "active"}, lock=view.version)
    a.projects[key] = made.id


def task(a: Agency, project_key: str, title: str, who: str, start: date, end: date, hours: int, role: str,
         deliverable: dict[str, Any] | None = None, priority: str = "medium") -> None:  # fmt: skip
    from contexts.delivery.application import tasks

    made = tasks.create_task(a.actor(manager_of(project_key)), {
        "project_id": str(a.projects[project_key]), "title": title, "assignee_id": str(a.mid(who)),
        "start_date": start.isoformat(), "due_date": end.isoformat(), "estimate_minutes": hours * 60,
        "priority": priority, "job_role_id": str(a.ids["roles"][role]),
    })  # fmt: skip
    a.work.append(Work(made.id, project_key, who, start, end, deliverable))


def from_template(a: Agency, project_key: str, assignments: dict[str, str]) -> None:
    """Give the template's tasks to people, keeping the template's dates."""
    from contexts.delivery.application import tasks

    pm = a.actor(manager_of(project_key))
    for t in tasks.list_tasks(pm, project_id=a.projects[project_key]):
        if t.title not in assignments:
            continue
        who = assignments[t.title]
        made = tasks.update_task(pm, t.id, {"assignee_id": str(a.mid(who))}, lock=t.version)
        start = made.start_date or a.start
        spec = None
        if t.title == "Key visual":
            spec = {"type": "post", "title": "Winter key visual", "caption": "Warm up with Mansoura.",
                    "platform": "Instagram"}  # fmt: skip
        if t.title == "TV spot edit":
            spec = {"type": "video", "title": "Winter TV spot", "length": "30"}
        a.work.append(Work(made.id, project_key, who, start, made.due_date or start, spec))


def monthly_content(a: Agency, first: date, last: date) -> None:
    """The retainers' work for one month, planned by the project managers on its first working day."""
    month, month_name = first.strftime("%B"), first.strftime("%B %Y")
    mid = first + timedelta(days=(last - first).days // 2)
    odd = first.month % 2
    task(a, "cleopatra", f"{month} account coordination", "pm1", first, last, 18, "Project manager")
    task(a, "cleopatra", f"{month} art direction", "design_lead", first, last, 16, "Art director")
    task(a, "cleopatra", f"{month} content calendar", "writer", first, first + timedelta(days=3), 10, "Copywriter")
    task(a, "cleopatra", f"{month} posts", "designer1" if odd else "designer2", first + timedelta(days=2),
         mid + timedelta(days=4), 36, "Designer",
         {"type": "post", "title": f"Cleopatra posts, {month_name}", "caption": f"Glow all {month}.",
          "platform": "Instagram"})  # fmt: skip
    task(a, "cleopatra", f"{month} stories and reels", "designer2" if odd else "designer1", mid,
         last - timedelta(days=2), 24, "Designer")  # fmt: skip
    task(a, "paynile", f"{month} account coordination", "pm2", first, last, 18, "Project manager")
    task(a, "paynile", f"{month} video direction", "video_lead", first, last, 14, "Video editor")
    task(a, "paynile", f"{month} explainer video", "editor1", first + timedelta(days=1), mid + timedelta(days=6), 40,
         "Video editor", {"type": "video", "title": f"PayNile explainer, {month_name}", "length": "45"})  # fmt: skip
    task(a, "paynile", f"{month} social cut-downs", "editor2", mid, last - timedelta(days=1), 22, "Video editor")
    task(a, "paynile", f"{month} app store visuals", "designer3", first + timedelta(days=3), mid, 16, "Designer")
    task(a, "paynile", f"{month} blog articles", "writer", first + timedelta(days=4), last - timedelta(days=3), 18,
         "Copywriter")  # fmt: skip
    task(a, "luxor", f"{month} offers pages", "designer3", mid, last - timedelta(days=1), 14, "Designer")
    task(a, "internal", f"{month} studio reviews", "head", first, last, 20, "Art director")


def last_week_work(a: Agency, sunday: date) -> None:
    """Quick pieces in the last week, so that today something waits: a post with the client in the portal, and a set
    of concepts handed in on Thursday evening that its manager has not reviewed yet."""
    thursday = sunday + timedelta(days=4)
    task(a, "cleopatra", "New Year greeting post", "designer1", sunday, thursday - timedelta(days=1), 6, "Designer",
         {"type": "post", "title": "Cleopatra New Year greeting", "caption": "A glowing 2027 to you.",
          "platform": "Instagram"}, priority="high")  # fmt: skip
    task(a, "cleopatra", "Ramadan reels concepts", "designer2", sunday, thursday, 8, "Designer",
         {"type": "post", "title": "Ramadan reels: three concepts", "caption": "Three routes for the reels.",
          "platform": "TikTok"})  # fmt: skip


# the working day ---------------------------------------------------------------------------------------------------


def log_day(a: Agency, day: date) -> None:
    """Everyone's time on their tasks of the day; a task's first day starts it."""
    from contexts.delivery.application import tasks
    from contexts.resourcing.application import time

    for who in [k for k, h in HOURS.items() if h]:
        if any(s <= day <= e for s, e in a.leave.get(who, [])):
            continue
        mine = [w for w in a.work if w.who == who and w.start <= day <= w.end and not w.handed_in]
        if not mine:
            continue
        minutes = HOURS[who] * 60 + a.rng.choice((-45, -30, -15, 0, 0, 15, 30))
        share = max(15, (minutes // len(mine)) // 15 * 15)
        with act(day, 17, 30):
            worker = a.actor(who)
            for w in mine:
                if not w.started:
                    view = tasks.get_task(worker, w.task_id)
                    if view.status in ("backlog", "to_do"):
                        tasks.set_status(worker, w.task_id, "in_progress", lock=view.version)
                    w.started = True
                time.log_time(worker, task_id=w.task_id, day=day, minutes=share, own=True)


def hand_in(a: Agency, day: date) -> None:
    """Work whose last day has come is handed in: its deliverable submitted for review, the task for approval."""
    from contexts.delivery.application import deliverables, tasks

    for w in [w for w in a.work if w.end <= day and w.started and not w.handed_in]:
        with act(day, 18):
            worker = a.actor(w.who)
            spec = w.deliverable
            if spec:
                values = ({"caption": spec["caption"], "platform": spec["platform"]} if spec["type"] == "post"
                          else {"length": spec["length"]})  # fmt: skip
                made = deliverables.create_deliverable(a.actor(manager_of(w.project)), a.projects[w.project], {
                    "deliverable_type_id": str(a.ids["post_type" if spec["type"] == "post" else "video_type"]),
                    "title": spec["title"], "task_id": str(w.task_id), "contributor_id": str(a.mid(w.who)),
                    "values": values,
                })  # fmt: skip
                deliverables.submit_version(worker, made.id, {
                    "link": f"https://files.horus.example/{made.id.hex[:10]}", "note": "Ready for review.",
                }, lock=made.lock)  # fmt: skip
                spec["id"] = made.id
            view = tasks.get_task(worker, w.task_id)
            tasks.set_status(worker, w.task_id, "in_review", lock=view.version)
            w.handed_in = day


def review_handed_in(a: Agency, day: date) -> None:
    """The next morning: managers approve the work handed in and send approved deliverables to the client."""
    from contexts.delivery.application import client_reviews, deliverables, tasks

    for w in [w for w in a.work if w.handed_in and w.handed_in < day and not w.done]:
        with act(day, 9, 30):
            spec = w.deliverable or {}
            if spec.get("id"):
                settle(a, deliverables.REVIEW_REQUEST, spec["id"], comment="Clean work. Ready for the client.",
                       prefer=(manager_of(w.project), "design_lead", "video_lead"))  # fmt: skip
            settle(a, tasks.QUALITY_REQUEST, w.task_id, comment="Done, thanks.",
                   prefer=(manager_of(w.project), "design_lead", "video_lead", "head"))  # fmt: skip
            w.done = True
            if spec.get("id") and f"client_{w.project}" in a.portal:
                client_reviews.request_review(a.actor("am1" if w.project == "cleopatra" else "am2"), spec["id"], {
                    "number": 1, "message": "Here is this month's work for your approval.",
                    "due_on": day + timedelta(days=5),
                })  # fmt: skip
                spec["sent"] = day


def client_decisions(a: Agency, day: date) -> None:
    """Clients decide in the portal two days after the work reaches them; what came in the last days still waits."""
    from contexts.delivery.application import client_reviews
    from contexts.delivery.models import ClientReview

    if day >= a.end - timedelta(days=1):
        return
    for w in a.work:
        spec = w.deliverable or {}
        if not spec.get("sent") or spec.get("decided") or (day - spec["sent"]).days < 2:
            continue
        with act(day, 12, 15):
            client = a.actor(f"client_{w.project}")
            review = ClientReview.objects.filter(deliverable_id=spec["id"]).order_by("-number").first()
            assert review is not None
            client_reviews.client_comment(client, a.clients[w.project], review.id, "Lovely, thank you.")
            client_reviews.client_decide(client, a.clients[w.project], review.id, number=review.number, approve=True,
                                         text="Approved from our side.")  # fmt: skip
            spec["decided"] = day


def hand_in_weeks(a: Agency, day: date) -> None:
    """Thursday evening: everyone who logged time hands in the week (one designer forgets the last one)."""
    from contexts.resourcing.application import time

    for key, h in HOURS.items():
        if not h or (key == "designer3" and day == a.end):
            continue
        with act(day, 18, 30):
            worker = a.actor(key)
            week = time.my_week(worker, day)
            if week.status in ("open", "rejected") and week.total_minutes:
                time.submit_week(worker, week.week_start, lock=week.version)


def approve_weeks(a: Agency, day: date) -> None:
    """Sunday morning: the leads approve last week's sheets. Once, a sheet goes back to be corrected."""
    from contexts.resourcing.application import time
    from contexts.resourcing.models import Timesheet

    with moment(day), tenant_context(AGENCY[0]):
        waiting = list(Timesheet.objects.filter(status="submitted").order_by("week_start")
                       .values_list("id", "membership_id"))  # fmt: skip
    for sheet_id, person in waiting:
        with act(day, 9, 45):
            if person == a.mid("designer2") and "returned" not in a.ids and (day - a.start).days > 21:
                settle(a, time.REQUEST_TYPE, sheet_id, decision="reject",
                       comment="Please move Thursday's hours to the reels task.", prefer=("design_lead",))  # fmt: skip
                a.ids["returned"] = sheet_id
            else:
                settle(a, time.REQUEST_TYPE, sheet_id, prefer=("design_lead", "video_lead", "head", "ops"))
    if "returned" in a.ids and not a.ids.get("resubmitted"):
        with act(day, 13):
            worker = a.actor("designer2")
            sheet = Timesheet.objects.get(id=a.ids["returned"])
            week = time.my_week(worker, sheet.week_start)
            time.submit_week(worker, week.week_start, lock=week.version)
            a.ids["resubmitted"] = True
        with act(day, 15):
            settle(a, time.REQUEST_TYPE, a.ids["returned"], prefer=("design_lead",))


# sales -------------------------------------------------------------------------------------------------------------


def sales_week(a: Agency, week: int, days: list[date]) -> None:
    """Calls and meetings each week, and the leads that come in."""
    from contexts.crm.application import activities, leads

    plan = [
        ("rep1", "call", "cleopatra", "Check-in on the retainer"),
        ("rep2", "meeting", "luxor", "Winter offers"),
        ("sales_tl", "call", "paynile", "Plans for next quarter"),
        ("rep1", "email", "paynile", "Case study"),
    ]
    for (who, kind, client, subject), day in zip(plan, days, strict=False):
        with act(day, 11):
            made = activities.create_activity(a.actor(who), {"kind": kind, "subject": subject},
                                              links={"company_id": a.clients[client]})  # fmt: skip
        if day < a.end:
            with act(day, 16):
                view = activities.get_activity(a.actor(who), made.id)
                activities.finish_activity(a.actor(who), made.id, status="done", outcome="Next step agreed.",
                                           expected_version=view.version)  # fmt: skip
    for lead_week, weekday, name, company, contact, email, value, owner, follows in LEADS:
        if lead_week != week or weekday >= len(days):
            continue
        with act(days[weekday], 10, 20):
            lead = leads.create_lead(a.actor(owner), {
                "name": name, "company_name": company, "contact_name": contact, "email": email, "currency": "EGP",
                "value_minor": value * 100,
            }, owner_id=a.mid(owner))  # fmt: skip
        a.leads[company] = (lead.id, owner, list(follows), days[weekday])


def advance_leads(a: Agency, day: date) -> None:
    """A lead moves on every four days or so; converting needs the rep's confirmation (L-3)."""
    from contexts.crm.application import leads

    for company, (lead_id, owner, follows, since) in list(a.leads.items()):
        if not follows or (day - since).days < 4:
            continue
        with act(day, 14):
            step = follows.pop(0)
            if step == "converted":
                a.converted[company] = leads.convert_lead(a.actor(owner), lead_id, confirmed=True,
                                                          expected_close=day + timedelta(days=30))  # fmt: skip
            else:
                view = leads.get_lead(a.actor(owner), lead_id)
                leads.update_lead(a.actor(owner), lead_id, {}, expected_version=view.version, status=step)
        a.leads[company] = (lead_id, owner, follows, day)


def won(a: Agency, day: date, later: Callable[[int], date], key: str, company: str, rep: str, author: str,
        title: str, lines: list[dict[str, Any]], discount: int, signer: str) -> bool:  # fmt: skip
    """A converted lead won through a proposal: written on day 0 (a discount goes to the sales director first), sent
    two working days later, accepted two after that; the agreement is approved and active the same afternoon."""
    from contexts.commercial.application import agreements, decisions, proposals
    from contexts.crm.models import Opportunity

    state = a.ids.setdefault(f"deal_{key}", {})
    if company not in a.converted or key in a.agreements:
        return False
    opp = a.converted[company]
    if "proposal" not in state:
        with act(day, 11):
            a.clients[key] = Opportunity.objects.get(id=opp).company_id
            stage(a, opp, rep, "Proposal")
            state["proposal"] = write_proposal(a, opp, rep, lines, title, discount).id
        if discount:
            with act(day, 15):
                settle(a, proposals.DISCOUNT_REQUEST, state["proposal"],
                       comment="A first project with them: the discount is fine.", prefer=("sales_dir",))  # fmt: skip
        state["sent_on"], state["signed_on"] = later(2), later(4)
    if day == state["sent_on"]:
        with act(day, 10):
            p = proposals.get_proposal(a.actor(rep), state["proposal"])
            _, state["token"] = proposals.send(a.actor(rep), p.id, email=f"{signer.split()[0].lower()}@{key}.example",
                                               lock=p.lock)  # fmt: skip
            stage(a, opp, rep, "Negotiation")
    if day == state["signed_on"] and "token" in state:
        with moment(day, 13, 20):
            decisions.decide(state["token"], accept=True, name=signer, comment="", ip="196.219.40.12",
                             user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) Safari/605.1.15")  # fmt: skip
            relay()
        with act(day, 16):
            made = agreements.from_proposal(a.actor(author), state["proposal"], kind="fixed", confirm_won=True)
            approve_agreement(a, key, author, made.id, {
                "start_date": day.isoformat(), "end_date": (day + timedelta(days=75)).isoformat(),
            }, split=(day + timedelta(days=2), day + timedelta(days=55)))  # fmt: skip
        return True
    return False


def deals(a: Agency, day: date, days: list[date]) -> None:
    """Mansoura Dairy and El Gouna Water are won; Red Sea Diving is lost; Giza Developments has not answered its
    proposal yet; PayNile's next quarter is a new deal."""
    from contexts.commercial.application import proposals
    from contexts.crm.application import opportunities
    from contexts.crm.models import Opportunity
    from contexts.delivery.application import campaigns

    index = days.index(day)

    def later(n: int) -> date:
        return days[min(index + n, len(days) - 1)]

    week = (day - a.start).days // 7
    vat, services = a.ids["vat"], a.ids["services"]

    def line(service: str, quantity: int, **extra: str) -> dict[str, Any]:
        return {"service_id": str(services[service]), "quantity": str(quantity), "tax_code_id": vat, **extra}

    if won(a, day, later, "mansoura", "Mansoura Dairy", "rep1", "rep1", "Winter campaign 2026",
           [line("strategy", 16), line("post", 24), line("video", 4)], 0, "Ingy Salah"):  # fmt: skip
        kickoff = later(2)
        with act(day, 17):
            project(a, "mansoura", "Mansoura winter campaign", "mansoura", kickoff, kickoff + timedelta(days=45),
                    [("am2", "Account manager"), ("design_lead", "Art direction"), ("writer", "Copy"),
                     ("designer2", "Designer"), ("video_lead", "Video"), ("editor2", "Editor")],
                    agreement=True, template=True,
                    description="Key visual, social posts and a 30-second TV spot for the winter range.")  # fmt: skip
            client_user(a, "mansoura", "am2")
            from_template(a, "mansoura", {
                "Brief and kickoff": "design_lead", "Key visual": "design_lead", "Campaign copy": "writer",
                "Social adaptations": "designer2", "TV spot edit": "editor2",
            })  # fmt: skip
            campaigns.create_campaign(a.actor("pm1"), {
                "company_id": str(a.clients["mansoura"]), "project_id": str(a.projects["mansoura"]),
                "name": "Winter warmth 2026", "channels": ["Meta", "TikTok", "TV"], "objective": "Awareness",
                "start_date": (kickoff + timedelta(days=35)).isoformat(),
                "end_date": (kickoff + timedelta(days=80)).isoformat(), "status": "planned",
                "media_budget_minor": 60_000_000, "currency": "EGP",
            })  # fmt: skip

    if won(
        a,
        day,
        later,
        "gouna",
        "El Gouna Water",
        "rep2",
        "rep2",
        "Brand film",
        [line("strategy", 10), line("video", 5, description_ar="فيلم العلامة التجارية")],
        1200,
        "Tamer Lotfy",
    ):
        start = later(3)
        with act(day, 17):
            project(a, "gouna", "El Gouna brand film", "gouna", start, start + timedelta(days=60),
                    [("am1", "Account manager"), ("video_lead", "Director"), ("writer", "Script"),
                     ("editor1", "Editor"), ("editor2", "Motion design"), ("design_lead", "Storyboard")],
                    agreement=True, description="A 60-second brand film shot in El Gouna.")  # fmt: skip
            task(a, "gouna", "Script", "writer", start, start + timedelta(days=6), 16, "Copywriter")
            task(a, "gouna", "Storyboard", "design_lead", start + timedelta(days=4), start + timedelta(days=12), 24,
                 "Art director")  # fmt: skip
            task(a, "gouna", "Shoot", "video_lead", start + timedelta(days=14), start + timedelta(days=18), 36,
                 "Video editor", priority="high")  # fmt: skip
            task(a, "gouna", "Motion graphics", "editor2", start + timedelta(days=16), start + timedelta(days=40),
                 50, "Video editor")  # fmt: skip
            task(a, "gouna", "Edit and grade", "editor1", start + timedelta(days=19), start + timedelta(days=45), 70,
                 "Video editor", {"type": "video", "title": "El Gouna brand film", "length": "60"},
                 priority="high")  # fmt: skip

    if "Giza Developments" in a.converted and "giza" not in a.ids:
        opp = a.converted["Giza Developments"]
        with act(day, 15):
            a.clients["giza"] = Opportunity.objects.get(id=opp).company_id
            stage(a, opp, "sales_tl", "Discovery")
        a.ids["giza"] = opp
    if "giza" in a.ids and week == WEEKS - 1 and day.weekday() == 1:
        with act(day, 11):
            opp = a.ids["giza"]
            stage(a, opp, "sales_tl", "Proposal")
            p = write_proposal(a, opp, "sales_tl", [line("strategy", 30), line("post", 40), line("video", 6)],
                               "Compound launch", 0)  # fmt: skip
            proposals.send(a.actor("sales_tl"), p.id, email="rasha@giza.example", lock=p.lock)
            stage(a, opp, "sales_tl", "Negotiation")

    if week == 1 and day.weekday() == 1:
        with act(day, 12):
            deal = opportunities.create_opportunity(
                a.actor("rep2"), {"name": "Dive season campaign", "currency": "EGP", "value_minor": 42_000_000},
                company_id=a.clients["redsea"], owner_id=a.mid("rep2"),
            )  # fmt: skip
            stage(a, deal.id, "rep2", "Discovery")
            a.ids["redsea"] = deal.id
    if week == 4 and day.weekday() == 2:
        with act(day, 15):
            stage(a, a.ids["redsea"], "rep2", "Lost", "Chose a cheaper local studio")
    if week == WEEKS - 2 and day.weekday() == 0:
        with act(day, 12):
            deal = opportunities.create_opportunity(
                a.actor("sales_tl"), {"name": "Campaigns for next quarter", "currency": "EGP",
                                      "value_minor": 180_000_000},
                company_id=a.clients["paynile"], owner_id=a.mid("sales_tl"),
            )  # fmt: skip
            stage(a, deal.id, "sales_tl", "Discovery")


def change_order(a: Agency, day: date) -> None:
    """Cleopatra asks for six Ramadan reels: a change order on the retainer, approved, accepted, applied."""
    from contexts.commercial.application import agreements, decisions

    week = (day - a.start).days // 7
    if week == 8 and day.weekday() == 1:
        with act(day, 11):
            co = agreements.create_change_order(a.actor("am1"), a.agreements["cleopatra"], title="Ramadan reels",
                                                reason="Six extra reels for the Ramadan pre-launch.")  # fmt: skip
            co = agreements.set_change_lines(a.actor("am1"), co.id, [
                {"service_id": str(a.ids["services"]["post"]), "quantity_delta": "6", "tax_code_id": a.ids["vat"]},
            ], billing_date=None, lock=co.lock)  # fmt: skip
            co = agreements.submit_change_order(a.actor("am1"), co.id, lock=co.lock)
        with act(day, 15):
            settle(a, agreements.CHANGE_ORDER_REQUEST, co.id, comment="Priced at the rate card.",
                   prefer=("finance_mgr",))  # fmt: skip
            co = agreements.get_change_order(a.actor("am1"), co.id)
            _, token = agreements.send_change_order(a.actor("am1"), co.id, email="nadine@cleopatra.example",
                                                    language="en", lock=co.lock)  # fmt: skip
        a.ids["change"] = {"id": co.id, "token": token, "on": day}
    change = a.ids.get("change")
    if change and (day - change["on"]).days == 2:
        with moment(day, 13):
            decisions.decide(change["token"], accept=True, name="Nadine Fouad", comment="Go ahead.", ip="41.33.118.9",
                             user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_1) Mobile Safari")  # fmt: skip
            relay()
        with act(day, 16):
            co = agreements.get_change_order(a.actor("am1"), change["id"])
            agreements.apply_change_order(a.actor("am1"), change["id"], lock=co.lock)


# leave and expenses ------------------------------------------------------------------------------------------------


def plan_leave(a: Agency) -> list[tuple[str, str, date, date, int, str, str]]:
    """Leave dates, worked out before the replay so nobody logs time on a day off."""
    from contexts.people.application import calendar

    planned = []
    with moment(a.start), tenant_context(AGENCY[0]):
        for week, weekday, who, code, days, decision, reason in LEAVE:
            start = a.start + timedelta(weeks=week, days=weekday)
            working = [d.date for w in (0, 1) for d in calendar.week_of(start + timedelta(weeks=w))
                       if d.working and not d.holiday and d.date >= start][:days]  # fmt: skip
            planned.append((who, code, working[0], working[-1], days, decision, reason))
            if decision == "approve":
                a.leave.setdefault(who, []).append((working[0], working[-1]))
    return planned


def request_leave(a: Agency, day: date, planned: list[tuple[str, str, date, date, int, str, str]]) -> None:
    """Leave is asked for nine days ahead and decided the next working day (the last request still waits)."""
    from contexts.people.application import leave

    asked_ids, done = a.ids.setdefault("leave", {}), a.ids.setdefault("leave_asked", set())
    for who, code, start, end, days, decision, reason in planned:
        asked = start - timedelta(days=9)  # or the first working day after it
        if asked <= day and (who, start) not in done:
            done.add((who, start))
            with act(day, 11, 5):
                kind = next(t for t in leave.list_types() if t.code == code)
                asked_ids[(who, start)] = leave.request_leave(a.actor(who), {
                    "leave_type_id": str(kind.id), "start_date": start.isoformat(), "end_date": end.isoformat(),
                    "units": str(days), "reason": reason,
                })  # fmt: skip
        elif decision and asked < day and (who, start) in asked_ids:
            with act(day, 10, 40):
                comment = "Enjoy!" if decision == "approve" else "We need the video team through the year-end peak."
                settle(a, leave.REQUEST_TYPE, asked_ids.pop((who, start)), decision=decision, comment=comment)


def expenses_of(a: Agency, day: date) -> None:
    from contexts.expenses.application import expenses

    spent_ids = a.ids.setdefault("expenses", {})
    for week, weekday, who, description, category, amount, project_key, decision in EXPENSES:
        spent = a.start + timedelta(weeks=week, days=weekday)
        if project_key and project_key not in a.projects:
            continue
        if spent == day:
            with act(day, 16):
                data: dict[str, Any] = {"description": description, "category": category, "spent_on": day,
                                        "currency": "EGP", "amount_minor": amount,
                                        "no_receipt_reason": "Paper receipt handed to finance"}  # fmt: skip
                if project_key:
                    data.update(project_id=a.projects[project_key], rebill=category != "meals")
                made = expenses.create(a.actor(who), data)
                expenses.submit(a.actor(who), made.id, lock=made.version)
            spent_ids[(who, description)] = made.id
        elif decision and spent < day and (who, description) in spent_ids:
            with act(day, 11):
                comment = "" if decision == "approve" else "We have this font on the studio licence: use that one."
                settle(a, expenses.REQUEST_TYPE, spent_ids.pop((who, description)), decision=decision,
                       comment=comment, prefer=("pm1", "pm2", "ops", "finance_mgr"))  # fmt: skip


# invoices ----------------------------------------------------------------------------------------------------------


def invoice_run(a: Agency, day: date) -> None:
    """The month's first working day: the accountant runs the invoices, the finance manager issues them."""
    from contexts.billing.application import invoices, runs

    through = (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    with act(day, 10):
        run = runs.start(a.actor("finance"), legal_entity_id=a.ids["entity"], through=through, kinds=[],
                         company_ids=[])  # fmt: skip
    for row in run.proposals:
        with act(day, 14):
            view = invoices.get_invoice(a.actor("finance_mgr"), row.id)
            limit = invoices.threshold()
            if limit is not None and view.total_minor > limit:
                view = invoices.request_approval(a.actor("finance"), row.id, lock=view.version)
                settle(a, invoices.REQUEST_TYPE, row.id, prefer=("finance_mgr",))
                view = invoices.get_invoice(a.actor("finance_mgr"), row.id)
            issued = invoices.issue(a.actor("finance_mgr"), row.id, day=day, lock=view.version)
            a.invoices.append((issued.id, issued.company_id, issued.total_minor, day))


def payments_due(a: Agency, day: date) -> None:
    """Clients pay 12 to 25 days after an invoice is issued. Luxor's second invoice is still unpaid (overdue);
    PayNile paid only part of its second."""
    from contexts.billing.application import payments

    for n, (invoice_id, company_id, total, issued) in enumerate(a.invoices):
        if issued + timedelta(days=12 + (n * 5) % 14) != day:
            continue
        nth = sum(1 for i in a.invoices[: n + 1] if i[1] == company_id)
        if company_id == a.clients["luxor"] and nth == 2:
            continue
        amount = total * 6 // 10 if company_id == a.clients["paynile"] and nth == 2 else total
        with act(day, 12):
            payments.record(a.actor("finance"), {
                "company_id": company_id, "currency": "EGP", "amount_minor": amount, "received_on": day,
                "method": "transfer", "reference": f"CIB-{day:%m%d}-{n + 1:02d}",
                "allocations": [{"invoice_id": invoice_id, "amount_minor": amount}],
            })  # fmt: skip


# the story ---------------------------------------------------------------------------------------------------------


def working_days(a: Agency, until: date) -> list[date]:
    from contexts.people.application import calendar

    days, day = [], a.start
    with moment(a.start), tenant_context(AGENCY[0]):
        while day <= until:
            if any(d.date == day and d.working and not d.holiday for d in calendar.week_of(day)):
                days.append(day)
            day += timedelta(days=1)
    return days


def replay(a: Agency, log: Callable[[str], None]) -> None:
    month_end = (a.end.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    planned_days = working_days(a, month_end)  # this month's work is planned to its end
    days = [d for d in planned_days if d <= a.end]
    months: dict[tuple[int, int], list[date]] = {}
    for d in planned_days:
        months.setdefault((d.year, d.month), []).append(d)
    first_of_month = {ds[0] for ds in months.values()}
    leave_plan = plan_leave(a)

    with act(a.start, 9):  # go-live: the retainers' projects, their portal users and the month's content
        month_start = a.start.replace(day=1)
        project(a, "cleopatra", "Cleopatra social media", "cleopatra", month_start, None,
                [("am1", "Account manager"), ("design_lead", "Art direction"), ("designer1", "Designer"),
                 ("designer2", "Designer"), ("writer", "Copywriter")], agreement=True,
                description="Monthly posts, stories and reels for Cleopatra's Instagram and TikTok.")  # fmt: skip
        project(a, "paynile", "PayNile content and video", "paynile", month_start, None,
                [("am2", "Account manager"), ("video_lead", "Video lead"), ("editor1", "Editor"),
                 ("editor2", "Editor"), ("designer3", "Designer"), ("writer", "Copywriter")], agreement=True,
                description="An explainer video, app store visuals and blog articles every month.")  # fmt: skip
        project(a, "luxor", "Luxor Hotels website care", "luxor", month_start, None,
                [("am1", "Account manager"), ("designer3", "Designer")], agreement=True,
                description="Hourly design changes on the hotels' booking site.")  # fmt: skip
        project(a, "internal", "Studio craft and reviews", None, a.start, None,
                [("head", "Creative director"), ("design_lead", "Art director"), ("video_lead", "Video lead")],
                description="Internal: portfolio, creative reviews and studio improvements.")  # fmt: skip
        monthly_content(a, a.start, months[(a.start.year, a.start.month)][-1])
        client_user(a, "cleopatra", "am1")
        client_user(a, "paynile", "am2")

    for day in days:
        week = (day - a.start).days // 7
        if day in first_of_month and day != a.start:
            with act(day, 9):
                monthly_content(a, day, months[(day.year, day.month)][-1])
            invoice_run(a, day)
        if day.weekday() == 6:  # Sunday
            approve_weeks(a, day)
            sales_week(a, week, [d for d in days if (d - a.start).days // 7 == week])
        if day == a.end - timedelta(days=4):
            with act(day, 9, 15):
                last_week_work(a, day)
        review_handed_in(a, day)
        client_decisions(a, day)
        request_leave(a, day, leave_plan)
        log_day(a, day)
        hand_in(a, day)
        expenses_of(a, day)
        advance_leads(a, day)
        deals(a, day, days)
        change_order(a, day)
        payments_due(a, day)
        if day.weekday() == 3:  # Thursday
            hand_in_weeks(a, day)
            log(f"  week of {day - timedelta(days=4)} replayed")
    request_leave(a, days[-1] + timedelta(days=1), leave_plan)  # asked on Friday: still waiting

    last = days[-1]
    with act(last, 17):  # the weeks ahead: the schedule the operations manager keeps
        from contexts.delivery.application import projects
        from contexts.resourcing.application import bookings

        ops = a.actor("ops")
        sunday = last + timedelta(days=3)
        for who, project_key, minutes, weeks in (("editor1", "gouna", 30 * 60, 3), ("editor2", "gouna", 12 * 60, 3),
                                                 ("designer1", "cleopatra", 28 * 60, 4),
                                                 ("designer2", "mansoura", 24 * 60, 2),
                                                 ("designer3", "paynile", 20 * 60, 4),
                                                 ("writer", "paynile", 16 * 60, 4)):  # fmt: skip
            if project_key in a.projects:
                booking = {"membership_id": a.mid(who), "project_id": a.projects[project_key],
                           "confidence": "confirmed", "minutes": minutes}  # fmt: skip
                bookings.create(ops, booking, day=sunday, weeks=weeks)
        if "giza" in a.ids:
            bookings.create(ops, {"membership_id": a.mid("design_lead"), "project_id": None,
                                  "opportunity_id": a.ids["giza"], "confidence": "tentative", "minutes": 16 * 60},
                            day=sunday + timedelta(weeks=2), weeks=3)  # fmt: skip
        if "gouna" in a.projects:
            projects.save_risk(a.actor("pm2"), a.projects["gouna"], None, {
                "title": "Weather on the shoot days", "severity": "medium", "owner_id": str(a.mid("video_lead")),
                "mitigation": "Two spare days booked with the crew.",
            })  # fmt: skip


def read_notifications(a: Agency) -> None:
    """People read their notifications as they came; this week's are still unread."""
    from django.db.models import F

    from contexts.notifications.models import Notification

    with tenant_context(AGENCY[0]):
        Notification.objects.filter(created_at__lt=at(a.end - timedelta(days=4), 0)).update(
            read_at=F("created_at") + timedelta(hours=2)
        )


class Command(BaseCommand):
    help = "Recreate the demo database with an agency that has used Northstar for three months (development only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--out", required=True, help="where to write the sign-in details (JSON)")

    def handle(self, *args: Any, **options: Any) -> None:
        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith("_demo"):
            raise CommandError(f"refusing to reset {name!r}: set NS_DB_NAME to a database ending in _demo")
        recreate_database(name)
        today = clock.now().astimezone(CAIRO).date()
        end = today - timedelta(days=1)
        while end.weekday() != 3:  # the last Thursday before today
            end -= timedelta(days=1)
        start = end - timedelta(days=4) - timedelta(weeks=WEEKS - 1)  # a Sunday
        setup = start - timedelta(days=7)
        self.stdout.write(f"Horus Creative: set up from {setup}, live from {start} to {end}")
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            with moment(setup, 9):
                organization, owner = bootstrap_organization("Horus Creative", identity("karim@horus.example"))
            AGENCY[:] = [organization.id]
            a = Agency(start, end)
            with act(setup, 11):
                set_up_people(a, owner)
            with act(setup + timedelta(days=1), 10):
                set_up_catalogue(a)
            with act(setup + timedelta(days=2), 10):
                set_up_delivery(a)
            with act(setup + timedelta(days=3), 10):
                set_up_clients(a)
            with act(setup + timedelta(days=4), 10):
                carried_over_agreements(a)
                from contexts.onboarding.models import Onboarding

                Onboarding.objects.create(marks=dict.fromkeys(("import", "integrations"), "skipped"),
                                          finished_at=clock.now())  # fmt: skip
            replay(a, self.stdout.write)
            with moment(end, 20), tenant_context(AGENCY[0]):
                from contexts.analytics.application import refresh

                refresh.refresh()
            read_notifications(a)
        people = [{"email": f"{local}@horus.example", "name": person, "role": role}
                  for _, person, local, role, *_ in PEOPLE]  # fmt: skip
        clients = [{"email": email, "name": person, "role": "client_user (portal)"}
                   for person, email in PORTAL_USERS.values()]  # fmt: skip
        out = Path(options["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"password": PASSWORD, "organization": str(organization.id), "people": people,
                                   "clients": clients}, indent=2, ensure_ascii=False))  # fmt: skip
        self.stdout.write(f"demo database {name} ready; sign-in details in {out}")
