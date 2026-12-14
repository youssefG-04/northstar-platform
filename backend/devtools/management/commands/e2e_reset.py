"""Recreate the end-to-end database and seed it (TEST_STRATEGY §3: E2E creates its own prerequisites).

Refuses to run unless the configured database name ends in "_e2e", so it can never drop a real database.
Writes the seeded credentials (development-only, fixed) to --out for the Playwright suite.
"""

import json
import uuid
from pathlib import Path
from typing import Any

import psycopg
from allauth.account.models import EmailAddress
from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
from allauth.mfa.totp.internal.auth import TOTP
from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from psycopg import sql

from contexts.crm.application import activities as crm_activities
from contexts.crm.application import companies, contacts
from contexts.crm.application import leads as crm_leads
from contexts.crm.application import opportunities as crm_opportunities
from contexts.crm.application import settings as crm_settings
from contexts.iam.models import Identity, Membership, MembershipRole, RoleTemplate
from contexts.iam.policy import load_actor
from contexts.iam.services import bootstrap_organization
from contexts.org.application import commands as org
from kernel.tenancy import tenant_context

PASSWORD = "Nile-sunrise-2027!"  # noqa: S105 - fixed development-only credential for the e2e database
TOTP_SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"  # noqa: S105 - development-only
HR_TOTP_SECRET = "NBZCA3LBNZQWOZLSEBSTEZJAN5XGY6JB"  # noqa: S105  # gitleaks:allow - fixed e2e-only TOTP secret (Delta HR)
FINANCE_TOTP_SECRET = "MFXGI33ON5XGKIDJNZ2WOZLTEBSTEZJA"  # noqa: S105  # gitleaks:allow - fixed e2e-only TOTP secret (Delta finance)
LOTUS_TOTP_SECRET = "KRSXG5DTN5WGSZDJORSWY3DPEB2G6ZLM"  # noqa: S105  # gitleaks:allow - fixed e2e-only TOTP secret (Lotus Agency owner)
ADMIN_TOTP_SECRET = "KRUGS4ZANFZSA5DIMUQGC3DNNFXGIZJA"  # noqa: S105  # gitleaks:allow - fixed e2e-only TOTP secret (Delta Studio admin)
PAPYRUS_TOTP_SECRET = "OBQXA6LSOVZS243UOVSGS3ZNN53W4ZLS"  # noqa: S105  # gitleaks:allow - fixed e2e-only TOTP secret (Papyrus Studio owner)
SCARAB_TOTP_SECRET = "ONRWC4TBMIWW2ZLENFQS233XNZSXEIJB"  # noqa: S105  # gitleaks:allow - fixed e2e-only TOTP secret (Scarab Media owner)


def identity(email: str) -> Identity:
    person = Identity.objects.create_user(email, PASSWORD)
    EmailAddress.objects.create(user=person, email=email, verified=True, primary=True)
    return person


def member(organization_id: Any, person: Identity, role: str, status: str = "active") -> Membership:
    with tenant_context(organization_id):
        membership = Membership.objects.create(identity=person, status=status)
        MembershipRole.objects.create(membership=membership, template=RoleTemplate.objects.get(key=role))
    return membership


# Fictional clients of an Egyptian agency: English-only, Arabic-only and bilingual names; every lifecycle.
COMPANIES = [
    ("Nile Foods", "شركة النيل للأغذية", "client", "Food and beverage", "nilefoods.example", True),
    ("Cairo Digital Bank", "بنك القاهرة الرقمي", "client", "Banking", "cairodigital.example", True),
    ("Pyramid Telecom", "الهرم للاتصالات", "prospect", "Telecommunications", "pyramidtel.example", False),
    ("Alexandria Pharma", "الإسكندرية للأدوية", "client", "Pharmaceuticals", "alexpharma.example", False),
    ("Sinai Resorts", "منتجعات سيناء", "former", "Hospitality", "sinairesorts.example", False),
    ("Delta Motors", "دلتا موتورز", "prospect", "Automotive", "", False),
    ("Aswan Textiles", "", "prospect", "Textiles", "aswantextiles.example", False),
    ("", "واحة للتعليم", "client", "Education", "", False),
]
NILE_FOODS_CONTACTS = [
    {"name": "Salma Hassan", "job_title": "Marketing Director", "email": "salma@nilefoods.example",
     "phone": "+20 100 123 4567", "preferred_channel": "whatsapp"},
    {"name": "Omar Khaled", "job_title": "Brand Manager", "email": "omar@nilefoods.example",
     "preferred_channel": "email"},
    {"name": "منى عادل", "job_title": "مديرة التسويق الرقمي", "phone": "٠١٠٠ ٢٣٤ ٥٦٧٨", "preferred_channel": "phone"},
]  # fmt: skip


def seed_structure(actor: Any, reps: list[Membership]) -> dict[str, uuid.UUID]:
    """Sales department -> Enterprise sales (group) -> Enterprise team; SMB team directly under the department."""

    def unit(kind: str, en: str, ar: str, parent: uuid.UUID | None, function: str = "") -> uuid.UUID:
        return org.create_unit(actor, kind=kind, name_en=en, name_ar=ar, parent_id=parent, function=function).id

    units = {"sales": unit("department", "Sales", "المبيعات", None, "sales")}
    units["enterprise"] = unit("group", "Enterprise sales", "مبيعات الشركات", units["sales"])
    units["enterprise_team"] = unit("team", "Enterprise team", "فريق الشركات", units["enterprise"])
    units["smb"] = unit("team", "SMB team", "فريق الشركات الصغيرة", units["sales"])
    org.place_member(actor, units["enterprise_team"], reps[0].id, "follow")
    org.place_member(actor, units["smb"], reps[1].id, "follow")
    org.place_member(actor, units["smb"], reps[2].id, "follow")
    return units


def seed_crm(
    organization_id: Any, owner: Membership, account_manager: Membership, reps: list[Membership]
) -> dict[str, str]:
    ids: dict[str, str] = {}
    with tenant_context(organization_id):
        actor = load_actor(owner, mfa_enabled=True)
        seed_structure(actor, reps)
        owners = {"Nile Foods": reps[0].id, "Cairo Digital Bank": reps[1].id}
        for name_en, name_ar, lifecycle, industry, website, managed in COMPANIES:
            company = companies.create_company(
                actor,
                {"name_en": name_en, "name_ar": name_ar, "lifecycle": lifecycle, "industry": industry,
                 "website": website},
                account_manager_id=account_manager.id if managed else None,
                owner_id=owners.get(name_en),
            )  # fmt: skip
            ids[name_en or name_ar] = str(company.id)
        for fields in NILE_FOODS_CONTACTS:
            contacts.create_contact(actor, uuid.UUID(ids["Nile Foods"]), fields)
    return ids


# (name, client, stage, value in EGP, owner index or None for the Owner)
OPPORTUNITIES = [
    ("Brand refresh", "Pyramid Telecom", "Qualification", 300_000, None),
    ("App launch campaign", "Cairo Digital Bank", "Negotiation", 1_200_000, 1),
    ("Ramadan campaign", "Nile Foods", "Proposal", 450_000, 0),
    ("Social media retainer", "Alexandria Pharma", "Won", 960_000, None),
    ("Summer push", "Sinai Resorts", "Lost", 250_000, None),
]
LEADS = [
    ("Website redesign enquiry", "Delta Motors", "Hany Fawzy", "hany@deltamotors.example", 180_000, "contacted"),
    ("Retail launch", "Aswan Textiles", "Nadia Kamel", "nadia@aswantextiles.example", 90_000, "new"),
    ("طلب حملة رقمية", "واحة للتعليم", "سارة يوسف", "sara@waha.example", 120_000, "qualified"),
]


def seed_pipeline(
    organization_id: Any, owner: Membership, reps: list[Membership], ids: dict[str, str]
) -> dict[str, uuid.UUID]:
    """Opportunities in every stage (closes dated 15 Nov 2026, so screenshots are stable), leads and activities."""
    from datetime import UTC, datetime

    from kernel import clock

    opportunities: dict[str, uuid.UUID] = {}
    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 11, 15, 10, tzinfo=UTC))):
        actor = load_actor(owner, mfa_enabled=True)
        stages = {s.name_en: s.id for s in crm_settings.list_pipelines()[0].stages}
        for name, client, stage, value, rep in OPPORTUNITIES:
            created = crm_opportunities.create_opportunity(
                actor, {"name": name, "currency": "EGP", "value_minor": value * 100},
                company_id=uuid.UUID(ids[client]), owner_id=reps[rep].id if rep is not None else None,
            )  # fmt: skip
            opportunities[name] = created.id
            if stage != "Qualification":
                crm_opportunities.move_stage(
                    actor, created.id, stages[stage], expected_version=1, confirmed=True,
                    lost_reason="Budget moved to next year" if stage == "Lost" else "",
                )  # fmt: skip
        for name, company, contact, email, value, status in LEADS:
            lead = crm_leads.create_lead(
                actor, {"name": name, "company_name": company, "contact_name": contact, "email": email,
                        "currency": "EGP", "value_minor": value * 100},
            )  # fmt: skip
            if status != "new":
                crm_leads.update_lead(actor, lead.id, {}, expected_version=1, status=status)
        for kind, subject in (("call", "Kick-off call"), ("meeting", "Creative review")):
            crm_activities.create_activity(
                actor, {"kind": kind, "subject": subject}, links={"company_id": uuid.UUID(ids["Nile Foods"])}
            )
    return opportunities


SEED_DAY = (2026, 11, 15, 10)  # commercial documents are dated 15 Nov 2026 (stable screenshots), valid for a year


def seed_people(organization_id: Any, owner: Membership, colleagues: list[Membership]) -> None:
    """Nile Creative (baselines): a Creative department beside Sales, with teams and leads; positions, seniorities
    and skills; filled-in profiles. Written as data (the Owner does not manage profiles; HR would)."""
    from datetime import UTC, date, datetime

    from contexts.people.application import profiles, taxonomy
    from contexts.people.models import EmployeeProfile, ProfileSkill
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        actor = load_actor(owner, mfa_enabled=True)
        creative = org.create_unit(actor, kind="department", name_en="Creative", name_ar="الإبداع", parent_id=None).id
        design = org.create_unit(actor, kind="team", name_en="Design", name_ar="التصميم", parent_id=creative).id
        video = org.create_unit(actor, kind="team", name_en="Video", name_ar="الفيديو", parent_id=creative).id
        lead_design, designer, lead_video, editor = colleagues[5], colleagues[9], colleagues[11], colleagues[7]
        for unit, person in ((design, lead_design), (design, designer), (video, lead_video), (video, editor)):
            org.place_member(actor, unit, person.id, "follow")
        org.appoint_leader(actor, design, lead_design.id)
        org.appoint_leader(actor, video, lead_video.id)
        skill_rows = (
            ("Illustration", "الرسم التوضيحي", "Design"),
            ("Motion design", "التصميم المتحرك", "Design"),
            ("Video editing", "مونتاج الفيديو", "Video"),
            ("Copywriting", "كتابة المحتوى", "Content"),
        )
        skills = {
            en: taxonomy.save_skill(actor, None, {"name_en": en, "name_ar": ar, "category": cat}).id
            for en, ar, cat in skill_rows
        }
        position_rows = (
            ("Designer", "مصمم", ["Illustration"]),
            ("Video editor", "محرر فيديو", ["Video editing"]),
            ("Creative lead", "قائد إبداعي", ["Illustration", "Motion design"]),
        )
        positions = {
            en: taxonomy.save_position(
                actor, None, {"name_en": en, "name_ar": ar, "required_skill_ids": [str(skills[s]) for s in req]}
            ).id
            for en, ar, req in position_rows
        }
        levels = {
            en: taxonomy.save_seniority(actor, None, {"name_en": en, "name_ar": ar, "rank": rank}).id
            for en, ar, rank in (("Junior", "مبتدئ", 1), ("Mid-level", "متوسط", 2), ("Senior", "أول", 3))
        }  # fmt: skip
        profiles.ensure_profiles()
        details = (
            (lead_design, "NC-0106", "Creative lead", "Senior", None, date(2021, 9, 1), "full_time", 100),
            (designer, "NC-0110", "Designer", "Mid-level", lead_design, date(2024, 2, 1), "full_time", 100),
            (lead_video, "NC-0112", "Creative lead", "Senior", None, date(2022, 3, 15), "full_time", 100),
            (editor, "NC-0108", "Video editor", "Junior", lead_video, date(2025, 6, 1), "part_time", 60),
        )
        for person, number, position, level, manager, start, kind, capacity in details:
            EmployeeProfile.objects.filter(membership_id=person.id).update(
                employee_number=number, position_id=positions[position], seniority_id=levels[level],
                manager_id=manager.id if manager else None, start_date=start, employment_type=kind,
                capacity_percent=capacity, work_mode="hybrid" if kind == "part_time" else "office",
            )  # fmt: skip
        designer_profile = EmployeeProfile.objects.get(membership_id=designer.id)
        for skill, grade in (("Illustration", 4), ("Motion design", 3)):
            ProfileSkill(profile=designer_profile, skill_id=skills[skill], level=grade,
                         assessed_by_id=lead_design.id).save(force_insert=True)  # fmt: skip


def seed_leave(organization_id: Any, requester: Membership) -> None:
    """Nile Creative (baselines): the Design lead asks for two days. Nobody leads above him, so the chain falls back
    to the Owner, whose inbox and team view the screenshots show."""
    from datetime import UTC, datetime

    from contexts.people.application import leave
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        actor = load_actor(requester, mfa_enabled=False)
        annual = next(t for t in leave.list_types() if t.code == "annual")
        leave.request_leave(actor, {"leave_type_id": str(annual.id), "start_date": "2026-12-06",
                                    "end_date": "2026-12-07", "units": "2", "reason": "Family visit"})  # fmt: skip


ARABIC_ENTITY_NAMES = {"Nile": "نايل كرييتف ش.ذ.م.م", "Delta": "دلتا ستوديو", "Lotus": "لوتس للإبداع ش.ذ.م.م"}


def seed_finance_and_catalogue(actor: Any, prefix: str) -> dict[str, uuid.UUID]:
    """A legal entity with 14% VAT, two services with effort templates, and an EGP rate card."""
    from contexts.commercial.application import catalogue
    from contexts.finance.application import setup as finance

    entity = finance.save_entity(actor, None, {
        "name_en": f"{prefix} Creative LLC", "name_ar": ARABIC_ENTITY_NAMES[prefix],
        "country": "EG", "base_currency": "EGP", "prefix": prefix[:2].upper(), "tax_registration": "123-456-789",
        "address": "12 Nile Corniche, Cairo",
    })  # fmt: skip
    vat = finance.save_tax_code(actor, None, {
        "legal_entity_id": str(entity.id), "code": "VAT14", "name_en": "VAT 14%", "name_ar": "ضريبة القيمة المضافة ١٤٪",
        "rates": [{"rate_bp": 1400, "valid_from": "2017-07-01"}],
    })  # fmt: skip
    designer = catalogue.save_job_role(actor, None, {"name_en": "Designer", "name_ar": "مصمم"})
    editor = catalogue.save_job_role(actor, None, {"name_en": "Video editor", "name_ar": "محرر فيديو"})
    design = catalogue.save_service(actor, None, {
        "name_en": "Social media design", "name_ar": "تصميم منشورات التواصل", "unit": "deliverable",
        "category": "Social", "effort": [{"job_role_id": str(designer.id), "minutes_per_unit": 180}],
    })  # fmt: skip
    video = catalogue.save_service(actor, None, {
        "name_en": "Video production", "name_ar": "إنتاج فيديو", "unit": "day", "category": "Video",
        "effort": [{"job_role_id": str(editor.id), "minutes_per_unit": 480}],
    })  # fmt: skip
    catalogue.save_rate_card(actor, None, {
        "name": "Standard 2026", "currency": "EGP", "valid_from": "2026-01-01",
        "lines": [{"service_id": str(design.id), "price_minor": 350_000},
                  {"service_id": str(video.id), "price_minor": 2_500_000}],
    })  # fmt: skip
    return {"entity": entity.id, "vat": vat.id, "design": design.id, "video": video.id}


def _sent_proposal(actor: Any, opportunity_id: uuid.UUID, lines: list[dict[str, Any]], title: str) -> str:
    """An approved proposal marked sent, with a decision link (no e-mail in the seed). Returns the link token."""
    from contexts.commercial.application import acceptance, proposals
    from contexts.commercial.models import Proposal

    p = proposals.create_proposal(actor, opportunity_id, title=title, valid_days=365)
    p = proposals.set_lines(actor, p.id, lines, lock=p.lock)
    p = proposals.submit(actor, p.id, lock=p.lock)
    token = acceptance.issue(target_type="proposal", target_id=p.id, email="client@example.test", until=p.valid_until)
    Proposal.objects.filter(id=p.id).update(status="sent", version_lock=p.lock + 1)
    return token


def seed_commercial(organization_id: Any, owner: Membership, opportunities: dict[str, uuid.UUID]) -> dict[str, str]:
    """Nile Creative (baselines): a draft proposal with a discount above the threshold, and a sent one whose
    decision link is only viewed by the tests."""
    from datetime import UTC, datetime

    from contexts.commercial.application import proposals
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        actor = load_actor(owner, mfa_enabled=True)
        ids = seed_finance_and_catalogue(actor, "Nile")
        lines: list[dict[str, Any]] = [
            {"service_id": str(ids["design"]), "quantity": "12", "tax_code_id": str(ids["vat"]), "discount_bp": 1000,
             "description_ar": "تصميم منشورات رمضان"},
            {"service_id": str(ids["video"]), "quantity": "2", "tax_code_id": str(ids["vat"])},
        ]  # fmt: skip
        draft = proposals.create_proposal(actor, opportunities["Ramadan campaign"], valid_days=365)
        draft = proposals.set_lines(actor, draft.id, lines, lock=draft.lock)
        proposals.update_proposal(actor, draft.id, {"terms_en": "50% on signature, 50% on delivery.",
                                                     "terms_ar": "٥٠٪ عند التوقيع و٥٠٪ عند التسليم."},
                                  lock=draft.lock)  # fmt: skip
        token = _sent_proposal(actor, opportunities["Brand refresh"], lines[1:], "Brand refresh film")
    return {"view_token": token}


def seed_delta_commercial(organization_id: Any, owner: Membership, rep: Membership) -> dict[str, str]:
    """Delta Studio (tests change data here): the rep's own client and opportunity, with a proposal sent to the
    client; the journey accepts it through the link and turns it into an agreement."""
    from datetime import UTC, datetime

    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        ids = seed_finance_and_catalogue(load_actor(owner, mfa_enabled=True), "Delta")
        actor = load_actor(rep, mfa_enabled=False)
        company = companies.create_company(actor, {"name_en": "Atlas Foods", "name_ar": "أطلس للأغذية"})
        opportunity = crm_opportunities.create_opportunity(
            actor, {"name": "Atlas launch", "currency": "EGP", "value_minor": 6_000_000}, company_id=company.id
        )
        second = crm_opportunities.create_opportunity(
            actor, {"name": "Atlas social", "currency": "EGP", "value_minor": 4_200_000}, company_id=company.id
        )
        token = _sent_proposal(
            actor, opportunity.id,
            [{"service_id": str(ids["design"]), "quantity": "10", "tax_code_id": str(ids["vat"])}], "Atlas launch",
        )  # fmt: skip
    return {"accept_token": token, "draft_opportunity": str(second.id)}


def _delivery_setup(actor: Any) -> tuple[Any, Any]:
    """A launch template (phases with tasks by role, a milestone) and a social post type with a required caption."""
    from contexts.commercial.application import catalogue
    from contexts.delivery.application import deliverables, projects

    roles = {r.name_en: str(r.id) for r in catalogue.list_job_roles()}
    template = projects.save_template(actor, None, {
        "name_en": "Social campaign launch", "name_ar": "إطلاق حملة على التواصل الاجتماعي",
        "phases": [
            {"name_en": "Plan", "name_ar": "التخطيط", "tasks": [
                {"title_en": "Kickoff and brief", "title_ar": "اجتماع البدء والموجز", "offset_days": 0,
                 "duration_days": 2, "estimate_minutes": 180, "job_role_id": roles.get("Designer")},
            ]},
            {"name_en": "Produce", "name_ar": "الإنتاج", "tasks": [
                {"title_en": "Design posts", "title_ar": "تصميم المنشورات", "offset_days": 2, "duration_days": 8,
                 "estimate_minutes": 1200, "job_role_id": roles.get("Designer")},
                {"title_en": "Edit launch video", "title_ar": "مونتاج فيديو الإطلاق", "offset_days": 4,
                 "duration_days": 6, "estimate_minutes": 960, "job_role_id": roles.get("Video editor")},
            ]},
        ],
        "milestones": [{"title_en": "Go live", "title_ar": "الإطلاق", "offset_days": 20}],
    })  # fmt: skip
    post = deliverables.save_type(actor, None, {
        "name_en": "Social post", "name_ar": "منشور تواصل اجتماعي",
        "fields": [
            {"key": "caption", "label_en": "Caption", "label_ar": "النص المرافق", "kind": "long_text",
             "required": True},
            {"key": "platform", "label_en": "Platform", "label_ar": "المنصة", "kind": "choice", "required": True,
             "choices": ["Instagram", "TikTok", "Facebook"]},
            {"key": "publish_on", "label_en": "Publish on", "label_ar": "تاريخ النشر", "kind": "date"},
        ],
    })  # fmt: skip
    return template, post


def seed_delivery(organization_id: Any, owner: Membership, colleagues: list[Membership], client_id: Any) -> None:
    """Nile Creative (baselines): the Ramadan launch for Nile Foods from the template, with its team, the design
    work in progress, dependencies (one of them clashing on the timeline), a budget, a risk, a deliverable and the
    campaign."""
    from datetime import UTC, datetime

    from contexts.commercial.application import catalogue
    from contexts.delivery.application import campaigns, deliverables, projects, tasks
    from kernel import clock

    designer, lead_design, editor = colleagues[9], colleagues[5], colleagues[7]
    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        actor = load_actor(owner, mfa_enabled=True)
        template, post = _delivery_setup(actor)
        project = projects.create_project(actor, {
            "name": "Ramadan launch", "company_id": str(client_id), "template_id": str(template.id),
            "start_date": "2026-11-15", "description": "Posts and a launch film for Nile Foods' Ramadan range.",
        })  # fmt: skip
        for person, responsibility in ((lead_design, "Creative lead"), (designer, "Designer"), (editor, "Editor")):
            projects.add_member(actor, project.id, person.id, responsibility)
        work = {t.title: t for t in tasks.list_tasks(actor, project_id=project.id)}
        design = tasks.update_task(actor, work["Design posts"].id, {"assignee_id": str(designer.id)},
                                   lock=work["Design posts"].version)  # fmt: skip
        tasks.set_status(actor, design.id, "in_progress", lock=design.version)
        video = work["Edit launch video"]
        tasks.update_task(actor, video.id, {"assignee_id": str(editor.id)}, lock=video.version)
        # The timeline: design follows the brief; the video starts before the posts are done (a flagged clash, D-4).
        tasks.add_dependency(actor, design.id, work["Kickoff and brief"].id)
        tasks.add_dependency(actor, video.id, design.id)
        roles = {r.name_en: str(r.id) for r in catalogue.list_job_roles()}
        projects.set_budget(actor, project.id, [{"job_role_id": roles["Designer"], "minutes": 1800},
                                                {"job_role_id": roles["Video editor"], "minutes": 960}])  # fmt: skip
        projects.save_risk(actor, project.id, None, {
            "title": "Late product photos from the client", "severity": "high", "owner_id": str(lead_design.id),
            "mitigation": "Shoot stand-in photos in week one.",
        })  # fmt: skip
        deliverables.create_deliverable(actor, project.id, {
            "deliverable_type_id": str(post.id), "title": "Ramadan countdown post", "task_id": str(design.id),
            "contributor_id": str(designer.id),
            "values": {"caption": "Thirty days of taste.", "platform": "Instagram", "publish_on": "2027-02-17"},
        })  # fmt: skip
        campaigns.create_campaign(actor, {
            "company_id": str(client_id), "project_id": str(project.id), "name": "Ramadan 2027",
            "channels": ["Meta", "TikTok"], "objective": "Awareness", "start_date": "2027-02-15",
            "end_date": "2027-04-15", "status": "planned", "media_budget_minor": 25_000_000, "currency": "EGP",
        })  # fmt: skip


def seed_delta_delivery(organization_id: Any, owner: Membership) -> None:
    """Delta Studio (tests change data here): the same template and deliverable type, for the project manager."""
    from datetime import UTC, datetime

    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        _delivery_setup(load_actor(owner, mfa_enabled=True))


def seed_time(organization_id: Any, designer: Membership) -> None:
    """Nile Creative (baselines): the designer's week of 15 Nov 2026 on "Design posts", submitted for approval."""
    from datetime import UTC, date, datetime

    from contexts.delivery.application import tasks
    from contexts.resourcing.application import time
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 11, 19, 15, tzinfo=UTC))):
        actor = load_actor(designer, mfa_enabled=False)
        design = next(t for t in tasks.list_tasks(actor) if t.title == "Design posts")
        for day, minutes in ((15, 360), (16, 450), (17, 300), (18, 390)):
            note = "Countdown post drafts" if day == 15 else ""
            time.log_time(actor, task_id=design.id, day=date(2026, 11, day), minutes=minutes, note=note)
        week = time.my_week(actor, date(2026, 11, 15))
        time.submit_week(actor, week.week_start, lock=week.version)


def seed_schedule(organization_id: Any, owner: Membership, designer: Membership, colleague: Membership) -> None:
    """Nile Creative (baselines): November weeks with healthy, over-capacity and tentative work, and an open role."""
    from datetime import UTC, date, datetime

    from contexts.commercial.application import catalogue
    from contexts.crm.application import opportunities as crm
    from contexts.delivery.application import facts
    from contexts.people.models import LeaveRequest, LeaveType
    from contexts.resourcing.application import bookings
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 11, 16, 9, tzinfo=UTC))):
        actor = load_actor(owner, mfa_enabled=True)
        project = facts.open_projects(actor)[0].id
        deal = next(iter(crm.deal_refs(actor).values())).id
        role = next(r.id for r in catalogue.list_job_roles() if not r.archived)
        day = date(2026, 11, 15)

        def plan(who: dict[str, Any], minutes: int, start: date, weeks: int = 1, **work: Any) -> None:
            data = {"project_id": project, "confidence": "confirmed", "minutes": minutes, **who, **work}
            bookings.create(actor, data, day=start, weeks=weeks)

        on_deal = {"project_id": None, "opportunity_id": deal, "confidence": "tentative"}
        plan({"membership_id": designer.id}, 32 * 60, day, 3)
        plan({"membership_id": designer.id}, 12 * 60, date(2026, 11, 22))
        plan({"membership_id": designer.id}, 16 * 60, date(2026, 11, 29), 2, **on_deal)
        plan({"membership_id": colleague.id}, 20 * 60, day, 4)
        plan({"job_role_id": role}, 10 * 60, date(2026, 11, 29), 2)
        # approved leave in a planned week: hatched, and taken off capacity (N-12)
        LeaveRequest(membership_id=colleague.id, leave_type=LeaveType.objects.get(code="annual"), status="approved",
                     start_date=date(2026, 12, 8), end_date=date(2026, 12, 9), units=2,
                     per_year={"2026": "2.0"}).save(force_insert=True)  # fmt: skip


def seed_delta_time(organization_id: Any, owner: Membership, pm: Membership, rep: Membership) -> None:
    """Delta Studio: a project the PM manages, with the sales rep on it and a task assigned to them (the time
    journey: the PM logs time for the rep, the rep submits the week, the PM approves it)."""
    from contexts.delivery.application import projects, tasks
    from kernel import clock

    with tenant_context(organization_id):
        actor = load_actor(owner, mfa_enabled=True)
        project = projects.create_project(actor, {
            "name": "Delta brand book", "start_date": clock.now().date().isoformat(), "manager_id": str(pm.id),
        })  # fmt: skip
        projects.add_member(actor, project.id, rep.id, "Copywriter")
        task = tasks.create_task(actor, {
            "project_id": str(project.id), "title": "Write launch captions", "assignee_id": str(rep.id),
        })  # fmt: skip
        tasks.set_status(actor, task.id, "in_progress", lock=task.version)


def _agreement(
    actor: Any, client_id: uuid.UUID, name: str, kind: str, terms: dict[str, Any], total_minor: int
) -> uuid.UUID:
    """An approved agreement from a won deal (approval needs a second person, so it is set here)."""
    from contexts.commercial.application import agreements
    from contexts.commercial.models import Agreement, AgreementVersion
    from kernel import clock

    deal = crm_opportunities.create_opportunity(
        actor, {"name": name, "currency": "EGP", "value_minor": total_minor}, company_id=client_id
    )
    made = agreements.from_opportunity(actor, deal.id, kind=kind, confirm_won=True)
    agreements.update_draft(actor, made.id, terms, lock=made.lock)
    Agreement.objects.filter(id=made.id).update(status="active")
    AgreementVersion.objects.filter(agreement_id=made.id).update(status="approved", approved_at=clock.now())
    return made.id


def _terms(vat: Any, name: str, price_minor: int, **terms: Any) -> dict[str, Any]:
    line = {"description_en": name, "unit": "hour", "quantity": "10", "unit_price_minor": price_minor,
            "tax_code_id": str(vat)}  # fmt: skip
    return {"lines": [line], **terms}


EINVOICING = {"enabled": True, "activity_code": "7310", "item_code": "EG-123456789-7310", "branch": "0",
              "governorate": "Cairo", "city": "Maadi", "street": "Road 9", "building": "12"}  # fmt: skip


def seed_billing(organization_id: Any, owner: Membership, editor: Membership, client_id: Any) -> None:
    """Nile Creative (baselines): the November invoice run for Nile Foods. The retainer is issued, the first instalment
    of a film is still a draft, and time on an hourly agreement waits for approval. The retainer is paid; an invoice
    from March is partly paid and partly credited. The tax authority accepted the first and refused the second.
    Neither changes state with time, so the baselines stay valid."""
    from datetime import UTC, date, datetime

    from contexts.billing.application import credits, einvoices, invoices, payments, runs
    from contexts.crm.models import Company
    from contexts.delivery.application import projects, tasks
    from contexts.finance.application import setup as finance
    from contexts.resourcing.application import time
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 11, 19, 9, tzinfo=UTC))):
        actor = load_actor(owner, mfa_enabled=True)
        vat, entity = finance.list_tax_codes()[0].id, finance.active_entity(None).id
        _agreement(actor, client_id, "Social media retainer", "retainer", _terms(
            vat, "Design hours", 40_000, start_date="2026-11-01", retainer_fee_minor=4_500_000,
        ), 4_500_000)  # fmt: skip
        film = [{"due_date": day, "description": text, "amount_minor": 5_700_000}
                for day, text in (("2026-11-30", "On signature"), ("2027-01-31", "On delivery"))]  # fmt: skip
        film_id = _agreement(
            actor, client_id, "Factory film", "fixed", _terms(vat, "Film", 1_000_000, billing=film), 11_400_000
        )
        hourly = _agreement(actor, client_id, "Website care", "tm", _terms(vat, "Care hours", 60_000), 600_000)
        project = projects.create_project(actor, {
            "name": "Website care", "company_id": str(client_id), "agreement_id": str(hourly), "billable": True,
            "start_date": "2026-11-15",
        })  # fmt: skip
        projects.add_member(actor, project.id, editor.id, "Support")
        task = tasks.create_task(actor, {
            "project_id": str(project.id), "title": "Update product pages", "assignee_id": str(editor.id),
        })  # fmt: skip
        time.log_time(actor, task_id=task.id, day=date(2026, 11, 18), minutes=150, billable=True)
        run = runs.start(actor, legal_entity_id=entity, through=date(2026, 11, 30), kinds=[], company_ids=[])
        retainer = next(i for i in run.proposals if i.agreement_name == "Social media retainer")
        einvoices.save_profile(actor, entity, EINVOICING)
        Company.objects.filter(id=client_id).update(tax_id="204-918-337")
        einvoices.save_client_address(actor, retainer.id, {**EINVOICING, "kind": "B", "country": "EG"})

        def answer(invoice_id: Any, **values: str) -> None:
            [waiting] = einvoices.registration(actor, invoice_id).submissions
            einvoices.record(actor, waiting.id, **{"authority_id": "", "errors": "", **values})

        issued = invoices.issue(actor, retainer.id, day=date(2026, 11, 19), lock=retainer.version)
        answer(issued.id, authority_id="TZRKK8MFZCPSTW9XCYWBMKME11")
        old = invoices.create(actor, film_id)
        line = {"description_en": "Location permits", "description_ar": "تصاريح التصوير", "reason": "Paid for them",
                "quantity": "1", "unit_price_minor": 2_000_000, "tax_code_id": vat}  # fmt: skip
        old = invoices.update(actor, old.id, {"lines": [line]}, lock=old.version)

        def pay(amount: int, reference: str, day: date, view: invoices.InvoiceView, part: int) -> None:
            payments.record(actor, {
                "company_id": view.company_id, "currency": "EGP", "amount_minor": amount, "received_on": day,
                "method": "transfer", "reference": reference,
                "allocations": [{"invoice_id": view.id, "amount_minor": part}],
            })  # fmt: skip

        pay(5_130_000, "NBE-20931", date(2026, 11, 19), issued, 5_130_000)
        with clock.use_clock(clock.FrozenClock(datetime(2026, 3, 2, 9, tzinfo=UTC))):
            old = invoices.issue(actor, old.id, day=None, lock=old.version)
            answer(old.id, errors="The receiver's registration number is not active.")
            credit = {"line_id": old.lines[0].id, "amount_minor": 280_000}
            old = credits.credit(actor, old.id, reason="One permit was not needed", lines=[credit], bill_again=False,
                                 day=None, lock=old.version)  # fmt: skip
        pay(1_250_000, "NBE-18477", date(2026, 5, 4), old, 1_000_000)


def seed_expenses(organization_id: Any, owner: Membership, editor: Membership) -> None:
    """Nile Creative (baselines): an editor's expenses for a client, one of each outcome, and the Owner's draft."""
    from datetime import UTC, date, datetime

    from contexts.approvals.application import engine as approvals
    from contexts.delivery.application import facts as delivery
    from contexts.expenses.application import expenses
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 11, 19, 9, tzinfo=UTC))):
        approver, spender = load_actor(owner, mfa_enabled=True), load_actor(editor, mfa_enabled=False)
        project = next(p.id for p in delivery.own_projects(editor.id) if p.name == "Website care")

        def spend(actor: Any, day: int, description: str, category: str, amount: int, **extra: Any) -> Any:
            return expenses.create(actor, {
                "description": description, "category": category, "spent_on": date(2026, 11, day), "currency": "EGP",
                "amount_minor": amount, "no_receipt_reason": "Paid by phone", **extra,
            })  # fmt: skip

        spend(approver, 18, "Parking at the client", "travel", 12_000)
        for day, description, category, amount, decision in (
            (12, "Stock photos", "software", 185_000, "approve"),
            (14, "Team lunch", "meals", 96_000, "reject"),
            (17, "Product samples", "production", 240_000, ""),
        ):
            view = spend(spender, day, description, category, amount, project_id=project, rebill=category != "meals")
            expenses.submit(spender, view.id, lock=view.version)
            if decision:
                comment = "" if decision == "approve" else "Not part of this project"
                approvals.decide_subject(approver, expenses.REQUEST_TYPE, view.id, decision=decision, comment=comment)


def seed_analytics(organization_id: Any, owner: Membership, editor: Membership) -> None:
    """Nile Creative (baselines): what Insights shows for November 2026. Designers and video editors have a standard
    cost; the editor's week (the launch film, costed, and Website care, which has no job role and so no cost: N-17) is
    approved. The designer's week still waits, so the time baselines stay as they are. The read models are built at a
    fixed time; nothing rebuilds them in the e2e stack (no outbox relay), so the screenshots stay stable."""
    from datetime import UTC, date, datetime

    from contexts.analytics.application import refresh
    from contexts.approvals.application import engine as approvals
    from contexts.commercial.application import catalogue
    from contexts.delivery.application import tasks
    from contexts.resourcing.application import time
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 11, 19, 15, tzinfo=UTC))):
        approver, worker = load_actor(owner, mfa_enabled=True), load_actor(editor, mfa_enabled=False)
        roles = {r.name_en: r.id for r in catalogue.list_job_roles()}
        for role, cost in (("Designer", 35_000), ("Video editor", 42_000)):
            catalogue.save_cost_rate(approver, {"job_role_id": roles[role], "currency": "EGP", "cost_minor": cost,
                                                "valid_from": "2026-01-01"})  # fmt: skip
        film = next(t for t in tasks.list_tasks(worker) if t.title == "Edit launch video")
        for day, minutes in ((16, 300), (17, 330), (18, 270)):
            time.log_time(worker, task_id=film.id, day=date(2026, 11, day), minutes=minutes, own=True)
        week = time.my_week(worker, date(2026, 11, 15))
        week = time.submit_week(worker, week.week_start, lock=week.version)
        assert week.id is not None
        approvals.decide_subject(approver, time.REQUEST_TYPE, week.id, decision="approve", comment="")
    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 11, 20, 8, tzinfo=UTC))):
        refresh.refresh()


def client_user(organization_id: Any, email: str, name: str, company_id: Any) -> Membership:
    """What accepting a portal invitation leaves: a client membership that belongs to one company (SOD-8). Dated on
    the seed day, so screenshots that show when they joined stay valid."""
    from datetime import UTC, datetime

    from contexts.iam.models import Invitation
    from contexts.portal.models import PortalUser
    from kernel import clock

    person = identity(email)
    Identity.objects.filter(id=person.id).update(name=name)
    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        owner = Membership.objects.filter(roles__template__key="owner").earliest("id")
        membership = Membership.objects.create(identity=person, type=Membership.Type.CLIENT)
        MembershipRole.objects.create(membership=membership, template=RoleTemplate.objects.get(key="client_user"))
        invitation = Invitation.objects.create(
            email=email, member_type="client", role_keys=["client_user"], invited_by=owner,
            token_hash=uuid.uuid4().hex, expires_at=clock.now(), accepted_at=clock.now(), membership=membership,
        )  # fmt: skip
        PortalUser(company_id=company_id, invitation=invitation).save(force_insert=True)
    return membership


PORTAL_TEXTS: dict[str, dict[str, Any]] = {
    "en": {
        "winter": ("Winter season", "Winter offers post", "Warm rooms, cold sea.",
                   "Here is the winter post. Does the caption work for you?"),
        "summer": ("Summer launch", "Summer bottle post", "Cold water, all summer.", "The summer post, as discussed."),
        "shared": "We kept the blue from your brand book.",
        "internal": "Check the rights on the stock photo before release.",
        "spring": "Spring campaign", "retainer": "Social retainer", "content": ("Summer content", "Summer posts"),
    },
    "ar": {
        "winter": ("موسم الشتاء", "منشور عروض الشتاء", "غرف دافئة وبحر بارد.",
                   "هذا منشور الشتاء. هل يناسبكم النص المرافق؟"),
        "summer": ("إطلاق الصيف", "منشور زجاجة الصيف", "مياه باردة طوال الصيف.", "منشور الصيف كما اتفقنا."),
        "shared": "حافظنا على الأزرق من دليل علامتكم التجارية.",
        "internal": "تأكدوا من حقوق صورة المخزون قبل النشر.",
        "spring": "حملة الربيع", "retainer": "باقة التواصل الشهرية", "content": ("محتوى الصيف", "منشورات الصيف"),
    },
}  # fmt: skip


def seed_portal(organization_id: Any, owner: Membership, language: str = "en") -> dict[str, str]:
    """Lotus Agency, an agency of its own so the portal changes nobody else's screenshots. Its client Sun Hotels
    (baselines, never changed) waits on a post and a proposal, and has invoices paid and overdue; Oasis Water (the
    journeys change it) waits on a post and has a retainer to change (J8). The agency has its own accent. Its twin
    for the Arabic journeys writes the same in Arabic."""
    from datetime import UTC, date, datetime

    from contexts.billing.application import invoices, payments
    from contexts.billing.models import Invoice
    from contexts.commercial.models import Proposal
    from contexts.delivery.application import client_reviews, deliverables, projects
    from contexts.delivery.models import Deliverable, DeliverableVersion
    from contexts.portal.infrastructure.models import PortalBrand
    from kernel import clock

    with tenant_context(organization_id), clock.use_clock(clock.FrozenClock(datetime(*SEED_DAY, tzinfo=UTC))):
        actor = load_actor(owner, mfa_enabled=True)
        ids = seed_finance_and_catalogue(actor, "Lotus")
        _, post = _delivery_setup(actor)
        PortalBrand(accent="#0f766e").save(force_insert=True)

        def client(en: str, ar: str) -> uuid.UUID:
            return companies.create_company(actor, {"name_en": en, "name_ar": ar, "lifecycle": "client"}).id

        sun, oasis = client("Sun Hotels", "فنادق الشمس"), client("Oasis Water", "مياه الواحة")

        words = PORTAL_TEXTS[language]

        def waiting(company_id: uuid.UUID, project: str, title: str, caption: str, message: str) -> uuid.UUID:
            made = projects.create_project(actor, {"name": project, "company_id": str(company_id),
                                                   "start_date": "2026-11-15"})  # fmt: skip
            item = deliverables.create_deliverable(actor, made.id, {
                "deliverable_type_id": str(post.id), "title": title,
                "values": {"caption": caption, "platform": "Instagram"},
            })  # fmt: skip
            # approved inside the agency (the internal review is the approvals inbox's, covered elsewhere)
            Deliverable.objects.filter(id=item.id).update(status="approved")
            DeliverableVersion.objects.filter(deliverable_id=item.id).update(
                link=f"https://assets.lotus.example/{item.id.hex[:8]}", note=caption, submitted_at=clock.now(),
                decision="approved", decided_at=clock.now(),
            )  # fmt: skip
            client_reviews.request_review(actor, item.id, {"number": 1, "message": message})
            return item.id

        waiting(sun, *words["winter"])
        oasis_post = waiting(oasis, *words["summer"])
        client_reviews.comment(actor, oasis_post, words["shared"], client_visible=True)
        client_reviews.comment(actor, oasis_post, words["internal"])

        deal = crm_opportunities.create_opportunity(
            actor, {"name": words["spring"], "currency": "EGP", "value_minor": 4_000_000}, company_id=sun
        )
        _sent_proposal(actor, deal.id, [
            {"service_id": str(ids["design"]), "quantity": "8", "tax_code_id": str(ids["vat"])},
            {"service_id": str(ids["video"]), "quantity": "1", "tax_code_id": str(ids["vat"]),
             "description_ar": "فيلم قصير للربيع"},
        ], words["spring"])  # fmt: skip
        Proposal.objects.filter(opportunity_id=deal.id).update(sent_at=clock.now())

        retainer = _agreement(actor, sun, words["retainer"], "fixed", _terms(ids["vat"], "Social media", 300_000),
                              3_000_000)  # fmt: skip
        sent = []
        for month, paid in ((3, True), (4, False)):  # both long due: their state does not change with time
            with clock.use_clock(clock.FrozenClock(datetime(2026, month, 2, 9, tzinfo=UTC))):
                bill = invoices.create(actor, retainer)
                line = {"description_en": f"Social media, {('March', 'April')[month - 3]} 2026",
                        "description_ar": f"إدارة التواصل الاجتماعي، {('مارس', 'أبريل')[month - 3]} ٢٠٢٦",
                        "reason": "Monthly retainer", "quantity": "1", "unit_price_minor": 1_500_000,
                        "tax_code_id": ids["vat"]}  # fmt: skip
                bill = invoices.update(actor, bill.id, {"lines": [line]}, lock=bill.version)
                bill = invoices.issue(actor, bill.id, day=None, lock=bill.version)
                sent.append(bill.id)
            if paid:
                payments.record(actor, {
                    "company_id": bill.company_id, "currency": "EGP", "amount_minor": bill.total_minor,
                    "received_on": date(2026, month, 20), "method": "transfer", "reference": f"CIB-{month}0417",
                    "allocations": [{"invoice_id": bill.id, "amount_minor": bill.total_minor}],
                })  # fmt: skip
        Invoice.objects.filter(id__in=sent).update(sent_at=clock.now())
        # Oasis Water's retainer, which the change-order journey changes (J8); no invoice run bills it in tests
        title, description = words["content"]
        terms = _terms(ids["vat"], description, 150_000, start_date="2026-11-01", retainer_fee_minor=1_500_000)
        terms["lines"][0]["description_ar"] = PORTAL_TEXTS["ar"]["content"][1]
        content = _agreement(actor, oasis, title, "retainer", terms, 1_500_000)
    return {"sun_hotels": str(sun), "oasis_water": str(oasis), "oasis_post": str(oasis_post),
            "oasis_agreement": str(content)}  # fmt: skip


def seed_delta_billing(organization_id: Any, owner: Membership) -> None:
    """Delta Studio: an agreement of a new client with an instalment due today (the invoicing journey). Its invoices are
    registered with the tax authority."""
    from contexts.billing.application import einvoices
    from contexts.finance.application import setup as finance
    from kernel import clock

    with tenant_context(organization_id):
        actor = load_actor(owner, mfa_enabled=True)
        client = companies.create_company(actor, {
            "name_en": "Cedar Bank", "name_ar": "بنك الأرز", "tax_id": "311-204-778",
        })  # fmt: skip
        einvoices.save_profile(actor, finance.active_entity(None).id, EINVOICING)
        today = clock.now().date().isoformat()
        billing = [{"due_date": today, "description": "Launch instalment", "amount_minor": 1_140_000}]
        terms = _terms(finance.list_tax_codes()[0].id, "Launch", 100_000, billing=billing)
        _agreement(actor, client.id, "Cedar launch", "fixed", terms, 1_140_000)


def finished_onboarding(*organization_ids: Any) -> None:
    """Organizations seeded with their catalogue were set up by hand: their setup wizard is finished, so the home
    page's setup card stays off their screenshots."""
    from contexts.onboarding.models import Onboarding
    from kernel import clock

    for organization_id in organization_ids:
        with tenant_context(organization_id):
            Onboarding.objects.create(
                marks=dict.fromkeys(("import", "integrations"), "skipped"), finished_at=clock.now()
            )


def recreate_database(name: str, *, bucket: bool = True) -> None:
    """Drop, recreate and migrate a development database, and clear its Valkey db. The callers check the name."""
    if str(settings.CACHES["default"]["LOCATION"]).rstrip("/").endswith("/0"):
        raise CommandError("refusing to clear the development cache (db 0): set NS_CACHE_URL to another Valkey db")
    owner = settings.DATABASES["owner"]
    connections.close_all()
    with psycopg.connect(
        host=str(owner["HOST"]),
        port=str(owner["PORT"]),
        dbname="postgres",
        user=str(owner["USER"]),
        password=str(owner["PASSWORD"]),
        autocommit=True,
    ) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    call_command("migrate", database="owner", verbosity=0)
    if bucket:
        call_command("dev_bucket", verbosity=0)  # receipts are uploaded in tests
    cache.clear()  # rate-limit counters and cached permissions from earlier runs (each run has its own Valkey db)


def seed_delta(name: str, owner_identity: Identity, suffix: str) -> tuple[Any, dict[str, Any]]:
    """An organization the journeys change: Delta Studio for their English runs, and its twin for their Arabic runs
    (S1.13 part 5d), each with its own people (`sales@e2e.test`, `sales.ar@e2e.test`), so a journey runs the same way
    in both languages. Returns the organization and what the tests need of it."""
    delta, delta_owner = bootstrap_organization(name, owner_identity)

    def person(role_name: str, role: str, secret: str = "") -> tuple[Membership, dict[str, str]]:
        email = f"{role_name}{suffix}@e2e.test"
        who = identity(email)
        if secret:
            TOTP.activate(who, secret)
        return member(delta.id, who, role), {"email": email, **({"totp_secret": secret} if secret else {})}

    rep, sales = person("sales", "sales_rep")
    _, admin = person("admin", "agency_admin", ADMIN_TOTP_SECRET)  # changes the sales structure in tests
    commercial = seed_delta_commercial(delta.id, delta_owner, rep)
    hr_member, hr = person("hr", "hr_manager", HR_TOTP_SECRET)  # edits profiles in tests (personal data, PERS)
    seed_delta_delivery(delta.id, delta_owner)
    pm_member, pm = person("pm", "project_manager")  # creates and closes projects
    seed_delta_time(delta.id, delta_owner, pm_member, rep)
    seed_delta_billing(delta.id, delta_owner)
    _, finance = person("finance", "finance_manager", FINANCE_TOTP_SECRET)  # runs and issues invoices in tests
    with tenant_context(delta.id):  # HR is the rep's line manager: the first step of the rep's leave chain
        from contexts.people.application.profiles import ensure_profiles
        from contexts.people.models import EmployeeProfile

        ensure_profiles()
        EmployeeProfile.objects.filter(membership_id=rep.id).update(manager_id=hr_member.id)
    people = {"sales": sales, "admin": admin, "hr": hr, "pm": pm, "finance": finance}
    return delta, {"organization": str(delta.id), "people": people, "rep": str(rep.id), "commercial": commercial}


def seed_lotus(name: str, suffix: str, language: str) -> tuple[Any, dict[str, Any]]:
    """Lotus Agency, whose clients use the portal, for the journeys' English runs, and its twin for their Arabic runs
    (S1.13 part 5d): the owner (`lotus@e2e.test`, `lotus.ar@e2e.test`), a finance manager who approves change orders,
    Oasis Water's portal user, and a request for support access from Northstar support."""
    from contexts.iam import support

    owner = identity(f"lotus{suffix}@e2e.test")
    TOTP.activate(owner, LOTUS_TOTP_SECRET)
    lotus, admin = bootstrap_organization(name, owner)
    portal = seed_portal(lotus.id, admin, language)
    oasis = f"oasis{suffix}@e2e.test"
    client_user(lotus.id, oasis, "كريم فتحي" if language == "ar" else "Karim Fathy", portal["oasis_water"])
    finance = identity(f"lotus.finance{suffix}@e2e.test")
    TOTP.activate(finance, FINANCE_TOTP_SECRET)
    member(lotus.id, finance, "finance_manager")  # approves change orders the owner prepares (J8)
    reason = {"en": "Lotus's invoice PDFs have failed to render since Monday.",
              "ar": "ملفات PDF لفواتير لوتس لا تظهر منذ يوم الاثنين."}[language]  # fmt: skip
    with tenant_context(lotus.id):
        support.request("support@e2e.test", reason, 24)
    return lotus, {
        "email": owner.email, "totp_secret": LOTUS_TOTP_SECRET, "organization": str(lotus.id),
        "finance": {"email": finance.email, "totp_secret": FINANCE_TOTP_SECRET}, "oasis": oasis, "portal": portal,
        "support_reason": reason,
    }  # fmt: skip


class Command(BaseCommand):
    help = "Drop, recreate, migrate and seed the e2e or demo database (development only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--out", required=True, help="where to write the seed description (JSON)")

    def handle(self, *args: Any, **options: Any) -> None:
        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith(("_e2e", "_demo")):
            raise CommandError(f"refusing to reset {name!r}: set NS_DB_NAME to a database ending in _e2e or _demo")
        recreate_database(name)

        owner_identity = identity("owner@e2e.test")
        TOTP.activate(owner_identity, TOTP_SECRET)
        recovery = RecoveryCodes.activate(owner_identity).get_unused_codes()
        nile, nile_owner = bootstrap_organization("Nile Creative", owner_identity)
        member(nile.id, identity("member@e2e.test"), "team_member")
        roles = ["sales_rep", "project_manager", "account_manager", "team_member", "finance_staff", "team_lead"]
        colleagues = []
        for i in range(14):
            colleague = member(
                nile.id,
                identity(f"colleague{i + 1:02d}@e2e.test"),
                roles[i % len(roles)],
                "suspended" if i == 3 else "active",
            )
            colleagues.append(colleague)
        reps = [colleagues[0], colleagues[6], colleagues[12]]  # colleague01, 07 and 13 are sales reps
        crm = seed_crm(nile.id, nile_owner, colleagues[2], reps)  # colleague03 is an account manager
        opportunities = seed_pipeline(nile.id, nile_owner, reps, crm)
        commercial = seed_commercial(nile.id, nile_owner, opportunities)
        seed_people(nile.id, nile_owner, colleagues)
        seed_leave(nile.id, colleagues[5])  # colleague06, the Design lead
        seed_delivery(nile.id, nile_owner, colleagues, crm["Nile Foods"])
        seed_time(nile.id, colleagues[9])
        seed_schedule(nile.id, nile_owner, colleagues[9], colleagues[8])
        seed_billing(nile.id, nile_owner, colleagues[7], crm["Nile Foods"])
        seed_expenses(nile.id, nile_owner, colleagues[7])
        seed_analytics(nile.id, nile_owner, colleagues[7])
        # Changes made by end-to-end tests happen in Delta Studio, so the seeded data behind the visual baselines (Nile
        # Creative) never changes; the Arabic runs of the journeys change its twin (S1.13 part 5d).
        delta, delta_seed = seed_delta("Delta Studio", owner_identity, "")
        delta_ar, delta_ar_seed = seed_delta("دلتا ستوديو", identity("owner.ar@e2e.test"), ".ar")

        operator = identity("support@e2e.test")  # Northstar support asks Lotus for access (SOD-7; admin.spec.ts)
        operator.name, operator.is_operator = "Mona Adel", True
        operator.save(update_fields=["name", "is_operator"])
        lotus, lotus_seed = seed_lotus("Lotus Agency", "", "en")
        lotus_ar, lotus_ar_seed = seed_lotus("لوتس للإبداع", ".ar", "ar")
        client_user(lotus.id, "client@e2e.test", "Salma Hassan", lotus_seed["portal"]["sun_hotels"])

        finished_onboarding(nile.id, delta.id, delta_ar.id, lotus.id, lotus_ar.id)
        # Two organizations just created, each by its own Owner (onboarding.spec.ts): Papyrus Studio is only looked at
        # (the wizard's screenshots); Scarab Media goes through the wizard, applying a pack and finishing.
        papyrus_owner = identity("papyrus@e2e.test")
        TOTP.activate(papyrus_owner, PAPYRUS_TOTP_SECRET)
        papyrus, _ = bootstrap_organization("Papyrus Studio", papyrus_owner)
        scarab_owner = identity("scarab@e2e.test")
        TOTP.activate(scarab_owner, SCARAB_TOTP_SECRET)
        scarab, _ = bootstrap_organization("Scarab Media", scarab_owner)

        seed = {
            "password": PASSWORD,
            "owner": {"email": "owner@e2e.test", "totp_secret": TOTP_SECRET, "recovery_codes": recovery},
            "member": {"email": "member@e2e.test"},
            **delta_seed["people"],
            "account": {"email": "colleague03@e2e.test"},  # Nile's account manager (home baselines)
            "designer": {"email": "colleague10@e2e.test"},  # Nile's designer, a team member (My work)
            "people": {"delta_rep": delta_seed["rep"], "nile_designer": str(colleagues[9].id)},
            "organizations": {"nile": str(nile.id), "delta": str(delta.id)},
            "companies": {"nile_foods": crm["Nile Foods"]},
            "commercial": {**commercial, **delta_seed["commercial"]},
            "delta_ar": delta_ar_seed,
            "lotus": lotus_seed,
            "lotus_ar": lotus_ar_seed,
            "clients": {"sun": "client@e2e.test", "oasis": lotus_seed["oasis"]},
            "portal": lotus_seed["portal"],
            "papyrus": {
                "email": "papyrus@e2e.test",
                "totp_secret": PAPYRUS_TOTP_SECRET,
                "organization": str(papyrus.id),
            },
            "scarab": {"email": "scarab@e2e.test", "totp_secret": SCARAB_TOTP_SECRET, "organization": str(scarab.id)},
        }
        out = Path(options["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(seed, indent=2))
        self.stdout.write(f"e2e database {name} ready; seed written to {out}")
