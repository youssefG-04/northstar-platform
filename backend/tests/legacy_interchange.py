"""A small legacy agency in the migration toolkit's interchange format (docs/migration/tools/transform.py), for the
legacy importer's tests (FR-MIG-01, N-24; ADR-0051)."""

import json
from pathlib import Path
from typing import Any

from contexts.migration.application import importer
from contexts.migration.domain.interchange import (
    AGREEMENTS_ITEM,
    BUDGETS_ITEM,
    CHECKS,
    INVOICES_ITEM,
    LOGINS_ITEM,
    MEDIA_ITEM,
    PAY_ITEM,
    PAYMENTS_ITEM,
    PROFILES_ITEM,
    SCHEDULES_ITEM,
    TIME_ITEM,
    sha256,
)
from kernel.ids import uuid7

SIGNED = "Mariam Fawzy (Owner) and Omar Nabil (Finance), 9 Dec 2026"


def ids(*names: str) -> dict[str, str]:
    return {n: str(uuid7()) for n in names}


class Legacy:
    """A small legacy agency in the interchange format: six logins (one an ended employee, one the legacy admin's
    placeholder), two departments and two teams, pay, skills, leave of three kinds and two archived tables."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.org = str(uuid7())
        self.i = ids(
            "le",
            "d_creative",
            "d_sales",
            "t_design",
            "t_sales",
            "pos",
            "sen_jr",
            "sen_sr",
            "lt_annual",
            "lt_sick",
            "lt_emergency",
            "lt_late",
            "r_approved",
            "r_emergency",
            "r_pending",
            "r_rejected",
        )
        people = ("owner", "hr", "lead", "member", "gone", "admin")
        self.m = ids(*people)  # memberships
        self.p = ids(*people[:5])  # profiles (the admin placeholder has none)
        self.who = ids(*people)  # identities
        self.entities: dict[str, list[dict[str, Any]]] = {}
        self.archives: dict[str, list[dict[str, Any]]] = {}
        self._build()

    def add(self, entity: str, row: dict[str, Any], table: str = "", legacy_id: Any = None) -> None:
        row = {"entity": entity, "organization_id": self.org, **row}
        if table:
            row["legacy"] = {"table": table, "id": legacy_id}
        self.entities.setdefault(entity, []).append(row)

    def _build(self) -> None:
        i, m, p = self.i, self.m, self.p
        self.add(
            "iam.organizations",
            {
                "id": self.org,
                "name": "Cairo Media",
                "default_currency": "EGP",
                "timezone": "Africa/Cairo",
                "status": "migrating",
            },
            "settings",
            "company",
        )
        self.add(
            "iam.legal_entities",
            {
                "id": i["le"],
                "legal_name_en": "Cairo Media LLC",
                "legal_name_ar": None,
                "country": "EG",
                "base_currency": "EGP",
                "tax_registration": None,
            },
        )
        week = {"workdays_python_weekday": [6, 0, 1, 2, 3], "first_day": 6, "hours_per_day": 8}
        for kind, value in (
            ("work_week", week),
            ("leave", {"count_mode": "workdays"}),
            ("approvals", {"leave_chain": ["leader"]}),
        ):
            self.add(
                "tenancy.policies", {"id": str(uuid7()), "kind": kind, "effective_from": "2020-01-05", "value": value}
            )
        self.add(
            "people.departments", {"id": i["d_creative"], "name_en": "Creative", "name_ar": None}, "departments", 1
        )
        self.add("people.departments", {"id": i["d_sales"], "name_en": "Sales", "name_ar": None}, "departments", 2)
        self.add(
            "people.teams",
            {
                "id": i["t_design"],
                "name_en": "Design",
                "department_id": i["d_creative"],
                "team_lead_id": p["lead"],
                "manager_id": None,
            },
            "teams",
            1,
        )
        self.add(
            "people.teams",
            {
                "id": i["t_sales"],
                "name_en": "Field sales",
                "department_id": i["d_sales"],
                "team_lead_id": None,
                "manager_id": None,
            },
            "teams",
            2,
        )
        self.add("people.positions", {"id": i["pos"], "title_en": "Designer", "title_ar": None}, "positions", 1)
        for skill in ("Figma", "Branding"):
            self.add("people.position_skills", {"id": str(uuid7()), "position_id": i["pos"], "skill": skill})
        self.add("people.seniorities", {"id": i["sen_sr"], "name_en": "Senior", "target_factor": 1.2}, "seniorities", 2)
        self.add("people.seniorities", {"id": i["sen_jr"], "name_en": "Junior", "target_factor": 0.8}, "seniorities", 1)

        roles = {
            "owner": ("organization_owner", "organization", None, ["COMP", "COST"]),
            "hr": ("hr_manager", "organization", None, ["COMP", "PERS", "HLTH", "PERF"]),
            "lead": ("team_lead", "team", i["t_design"], []),
            "member": ("team_member", "own", None, ["PERS"]),
            "gone": ("team_member", "own", None, []),
            "admin": ("agency_admin", "organization", None, []),
        }
        salaries = {"owner": 9_000_000, "hr": 4_500_000, "lead": 3_800_000, "member": 2_500_000, "gone": 2_000_000}
        for n, (template, scope, target, classes) in roles.items():
            email = f"{n}@cairo.test"
            self.add(
                "iam.identities",
                {"id": self.who[n], "email": email, "password_migrated": False, "status": "invitation_required"},
                "users",
                n,
            )
            self.add(
                "iam.memberships",
                {
                    "id": m[n],
                    "identity_id": self.who[n],
                    "type": "staff",
                    "status": "deactivated" if n == "gone" else "invited",
                    "employee_profile_id": p.get(n),
                },
            )
            self.add(
                "iam.membership_roles",
                {
                    "id": str(uuid7()),
                    "membership_id": m[n],
                    "role_template": template,
                    "scope": scope,
                    "scope_target_id": target,
                    "sensitive_classes": classes,
                    "legacy_role": n,
                },
            )
            if n == "admin":
                continue
            team = {"lead": i["t_design"], "member": i["t_design"]}.get(n)
            self.add(
                "people.employee_profiles",
                {
                    "id": p[n],
                    "membership_id": m[n],
                    "employee_number": f"CM-{len(self.entities['iam.memberships'])}",
                    "full_name_en": n.title() + " Person",
                    "full_name_ar": None,
                    "department_id": i["d_creative"],
                    "team_id": team,
                    "position_id": i["pos"] if n in ("lead", "member") else None,
                    "seniority_id": i["sen_jr"] if n == "member" else None,
                    "manager_id": p["lead"] if n == "member" else None,
                    "team_lead_id": None,
                    "employment_type": "Full time",
                    "work_mode": "flexible" if n == "member" else "office",
                    "start_date": "2021-02-01",
                    "status": "ended" if n == "gone" else "active",
                    "weekly_capacity_minutes": 2400,
                    "annual_leave_days": 21.0,
                },
                "employees",
                n,
            )
            self.add(
                "people.compensation_records",
                {
                    "id": str(uuid7()),
                    "employee_profile_id": p[n],
                    "class": "COMP",
                    "amount_minor": salaries[n],
                    "currency": "EGP",
                    "period": "monthly",
                    "effective_from": "2021-02-01",
                    "source_note": "current salary at migration",
                },
            )
            self.add(
                "people.personal_details",
                {
                    "id": str(uuid7()),
                    "employee_profile_id": p[n],
                    "class": "PERS",
                    "work_email": email,
                    "phone": f"+20 100 000 00{len(n)}",
                    "certifications": "CIPD" if n == "hr" else None,
                },
            )
            self.add(
                "people.leave_ledger_entries",
                {
                    "id": str(uuid7()),
                    "employee_profile_id": p[n],
                    "leave_type_id": i["lt_annual"],
                    "year": 2026,
                    "kind": "entitlement",
                    "days": 21.0,
                },
            )
        self.add(
            "people.skill_assessments",
            {
                "id": str(uuid7()),
                "employee_profile_id": p["member"],
                "skill": "Figma",
                "level": 4,
                "assessed_at": "2026-05-01",
            },
            "employee_skills",
            1,
        )
        self.add(
            "people.skill_assessments",
            {
                "id": str(uuid7()),
                "employee_profile_id": p["member"],
                "skill": "Motion",
                "level": None,
                "assessed_at": None,
            },
        )

        for key, name, unit, deducts, unpaid in (
            ("lt_annual", "Annual leave", "days", True, 0.0),
            ("lt_sick", "Sick leave", "days", False, 0.0),
            ("lt_emergency", "Emergency leave", "days", True, 0.0),
            ("lt_late", "Late arrival permission", "hours", False, 0.0),
        ):
            self.add(
                "people.leave_types",
                {"id": i[key], "name_en": name, "unit": unit, "deducts_balance": deducts, "unpaid_fraction": unpaid},
                "leave_types",
                key,
            )
        for key, who, kind, start, end, units, status in (
            ("r_approved", "member", "lt_annual", "2026-03-01", "2026-03-02", 2.0, "approved"),
            ("r_emergency", "member", "lt_emergency", "2026-04-05", "2026-04-05", 1.0, "approved"),
            ("r_pending", "member", "lt_annual", "2026-12-20", "2026-12-20", 1.0, "pending"),
            ("r_rejected", "hr", "lt_sick", "2026-02-10", "2026-02-10", 1.0, "rejected"),
        ):
            self.add(
                "people.leave_requests",
                {
                    "id": i[key],
                    "employee_profile_id": p[who],
                    "leave_type_id": i[kind],
                    "start_date": start,
                    "end_date": end,
                    "units": units,
                    "unit": "days",
                    "status": status,
                    "reason": "Family",
                    "decision_reason": None,
                    "class": "HLTH" if kind == "lt_sick" else None,
                },
                "leave_requests",
                key,
            )
            self.add(
                "people.leave_request_days",
                {"id": str(uuid7()), "leave_request_id": i[key], "day": start, "part": "full", "minutes": None},
            )
        for key, who, kind, days in (
            ("r_approved", "member", "lt_annual", -2.0),
            ("r_emergency", "member", "lt_emergency", -1.0),
        ):
            self.add(
                "people.leave_ledger_entries",
                {
                    "id": str(uuid7()),
                    "employee_profile_id": p[who],
                    "leave_type_id": i[kind],
                    "year": 2026,
                    "kind": "usage",
                    "days": days,
                    "leave_request_id": i[key],
                },
            )
        self.add(
            "people.leave_ledger_entries",
            {
                "id": str(uuid7()),
                "employee_profile_id": p["lead"],
                "leave_type_id": i["lt_annual"],
                "year": 2026,
                "kind": "legacy_adjustment",
                "days": -0.5,
            },
        )
        self.add(
            "people.holidays",
            {
                "id": str(uuid7()),
                "name_en": "Revolution Day",
                "day": "2026-07-23",
                "paid": True,
                "legal_entity_id": i["le"],
            },
            "holidays",
            1,
        )
        self.add(
            "people.employment_terms",
            {
                "id": str(uuid7()),
                "employee_profile_id": p["member"],
                "title": "Employment agreement",
                "start_date": "2021-02-01",
                "end_date": None,
                "notice_days": 30,
            },
            "contracts",
            1,
        )
        self._sales()
        self._work()
        self._money()
        self.archives["payroll"] = [
            {"id": 1, "employee_id": 4, "net_cents": 2_400_000, "month": "2026-10"},
            {"id": 2, "employee_id": 3, "net_cents": 3_600_000, "month": "2026-10"},
        ]
        self.archives["announcements"] = [{"id": 1, "title": "Office closed on Thursday"}]

    def _sales(self) -> None:
        """Clients, a pipeline, leads, opportunities, activities, targets, services, proposals and agreements, with
        the legacy's usual flaws: an invalid e-mail, an e-mail on two contacts, a company entered twice, one with no
        name, a discount that rounds on a half."""
        s = self.s = ids(
            "src_ref",
            "src_web",
            "st_new",
            "st_meeting",
            "st_lost",
            "stage_q",
            "stage_p",
            "stage_won",
            "stage_lost",
            "c_nile",
            "c_delta",
            "c_nile2",
            "c_blank",
            "k_hana",
            "k_omar",
            "k_blank",
            "l_won",
            "l_meeting",
            "l_lost",
            "o_won",
            "o_open",
            "o_lost",
            "a_meet",
            "a_chat",
            "a_blank",
            "svc_social",
            "svc_brand",
            "p_v1",
            "p_v2",
            "ag_nile",
            "ag_delta",
        )
        m, team = self.m, self.i["t_sales"]
        for key, name in (("src_ref", "Referral"), ("src_web", "Website")):
            self.add("crm.lead_sources", {"id": s[key], "name_en": name}, "lead_sources", key)
        for n, (key, name) in enumerate((("st_new", "New"), ("st_meeting", "Meeting Scheduled"), ("st_lost", "Lost"))):
            self.add("crm.lead_statuses", {"id": s[key], "name_en": name, "position": n + 1}, "lead_statuses", key)
        stages = (
            ("stage_q", "Qualification", "open", 20.0),
            ("stage_p", "Proposal", "open", 60.0),
            ("stage_won", "Won", "won", 100.0),
            ("stage_lost", "Lost", "lost", 0.0),
        )
        for n, (key, name, outcome, probability) in enumerate(stages):
            self.add(
                "crm.stages",
                {"id": s[key], "name_en": name, "outcome": outcome, "position": n + 1, "probability": probability},
                "pipeline_stages",
                key,
            )
        companies = (
            ("c_nile", "Nile Foods", "client", "https://nilefoods.example", "info@nilefoods.example", "lead"),
            ("c_delta", "Delta Bank", "prospect", None, "not-an-email", "member"),
            ("c_nile2", "Nile Foods", "client", None, None, "member"),
            ("c_blank", "", "prospect", None, None, "member"),
        )
        for key, name, lifecycle, website, email, owner in companies:
            self.add(
                "crm.companies",
                {
                    "id": s[key],
                    "name_en": name,
                    "name_ar": None,
                    "lifecycle": lifecycle,
                    "industry": "Food",
                    "website": website,
                    "email": email,
                    "phone": "+20 2 2345 6789" if key == "c_nile" else None,
                    "notes": None,
                    "owner_membership_id": m[owner],
                    "team_id": team,
                    "created_at": "2026-03-01T08:00:00Z",
                },
                "accounts",
                key,
            )
        contacts = (
            ("k_hana", "c_nile", "Hana Adel", "hana@nilefoods.example"),
            ("k_omar", "c_delta", "Omar Saleh", "hana@nilefoods.example"),
            ("k_blank", "c_blank", "Someone", None),
        )
        for key, company, name, email in contacts:
            self.add(
                "crm.contacts",
                {
                    "id": s[key],
                    "company_id": s[company],
                    "name": name,
                    "job_title": "Marketing Director",
                    "email": email,
                    "phone": None,
                    "preferred_channel": "email" if email else None,
                    "role": "Primary campaign contact",
                    "notes": None,
                    "owner_membership_id": m["lead"],
                    "created_at": "2026-03-02T08:00:00Z",
                },
                "contacts",
                key,
            )
        leads = (
            ("l_won", "st_meeting", "o_won", "lead"),
            ("l_meeting", "st_meeting", None, "member"),
            ("l_lost", "st_lost", None, "gone"),
        )
        for key, status, converted, owner in leads:
            self.add(
                "crm.leads",
                {
                    "id": s[key],
                    "name": f"Inquiry {key}",
                    "company_name": "Nile Foods",
                    "contact_name": None,
                    "email": f"{key}@inquiries.example",
                    "phone": None,
                    "industry": "Food",
                    "source_id": s["src_ref"],
                    "owner_membership_id": m[owner],
                    "team_id": team,
                    "expected_value_minor": 5_000_000,
                    "currency": "EGP",
                    "interested_services": ["Social media"],
                    "status_id": s[status],
                    "priority": "urgent",
                    "qualification": "Qualified",
                    "score": 72.0,
                    "next_followup": None,
                    "converted_opportunity_id": s[converted] if converted else None,
                    "notes": "Referred by a client.",
                    "created_at": "2026-03-03T08:00:00Z",
                },
                "leads",
                key,
            )
        opportunities = (
            ("o_won", "c_nile", "k_hana", "stage_won", 100.0, "2026-04-01", None),
            ("o_open", "c_delta", "k_omar", "stage_p", 60.4, None, None),
            ("o_lost", "c_delta", None, "stage_lost", 0.0, "2026-05-01", "Chose an incumbent"),
        )
        for key, company, contact, stage, probability, closed, reason in opportunities:
            self.add(
                "crm.opportunities",
                {
                    "id": s[key],
                    "name": f"Deal {key}",
                    "company_id": s[company],
                    "contact_id": s[contact] if contact else None,
                    "owner_membership_id": m["lead"],
                    "team_id": team,
                    "stage_id": s[stage],
                    "probability": probability,
                    "value_minor": 5_000_000,
                    "currency": "EGP",
                    "expected_close": "2026-04-01",
                    "actual_close": closed,
                    "services": ["Social media"],
                    "competitors": None,
                    "lost_reason": reason,
                    "converted_agreement_id": s["ag_nile"] if key == "o_won" else None,
                    "outcome": {"stage_won": "won", "stage_lost": "lost"}.get(stage, "open"),
                    "notes": "Two phases.",
                    "created_at": "2026-03-04T08:00:00Z",
                },
                "deals",
                key,
            )
        activities = (
            ("a_meet", "meeting", "planned", {"opportunity_id": s["o_open"]}),
            ("a_chat", "whatsapp", "completed", {"company_id": s["c_nile"]}),
            ("a_blank", "call", "planned", {"company_id": s["c_blank"]}),
        )
        for key, kind, status, links in activities:
            self.add(
                "crm.activities",
                {
                    "id": s[key],
                    "title": f"Follow up {key}",
                    "kind": kind,
                    "lead_id": None,
                    "contact_id": None,
                    "company_id": None,
                    "opportunity_id": None,
                    **links,
                    "owner_membership_id": m["lead"],
                    "due": "2026-11-20T11:00",
                    "status": status,
                    "outcome": None,
                    "notes": None,
                    "created_at": "2026-03-05T08:00:00Z",
                },
                "activities",
                key,
            )
        for n, (profile, unit, amount) in enumerate(((None, team, 10_000_000), (self.p["lead"], None, 4_000_000))):
            self.add(
                "crm.sales_targets",
                {
                    "id": str(uuid7()),
                    "title": "Target",
                    "employee_profile_id": profile,
                    "team_id": unit,
                    "month": "2026-11",
                    "target_minor": amount,
                    "currency": "EGP",
                },
                "sales_targets",
                n + 1,
            )
        for key, name, active in (("svc_social", "Social media", True), ("svc_brand", "Branding", False)):
            self.add(
                "commercial.services",
                {
                    "id": s[key],
                    "name_en": name,
                    "name_ar": None,
                    "description_en": None,
                    "unit": None,
                    "active": active,
                },
                "services",
                key,
            )
        proposals = (
            ("p_v1", 1, None, "approved", "declined", "2026-03-10T08:00:00Z"),
            ("p_v2", 2, "p_v1", "approved", "accepted", "2026-03-20T08:00:00Z"),
        )
        for key, version, parent, status, client, created in proposals:
            self.add(
                "commercial.proposals",
                {
                    "id": s[key],
                    "title": "Nile Foods campaign",
                    "opportunity_id": s["o_won"],
                    "legal_entity_id": self.i["le"],
                    "version": version,
                    "parent_id": s[parent] if parent else None,
                    "kind": "proposal",
                    "valid_until": "2026-04-30",
                    "discount_bp": 1000,
                    "status": status,
                    "client_status": client,
                    "currency": "EGP",
                    "legacy_total_minor": 5_000_000,
                    "owner_membership_id": m["lead"],
                    "notes": "Fees exclude media spend.",
                    "created_at": created,
                },
                "quotations",
                key,
            )
            for n, (service, price) in enumerate((("svc_social", 3_000_000), ("svc_brand", 2_555_555))):
                self.add(
                    "commercial.proposal_lines",
                    {
                        "id": str(uuid7()),
                        "proposal_id": s[key],
                        "service_id": s[service],
                        "description_en": f"Line {n}",
                        "quantity": 1.0,
                        "unit_price_minor": price,
                        "tax_code": "LEGACY_UNSPECIFIED",
                    },
                    "quotation_lines",
                    f"{key}-{n}",
                )
        agreements = (
            ("ag_nile", "c_nile", "o_won", "p_v2", "fixed", 5_000_000, "50% on approval; 50% on delivery."),
            ("ag_delta", "c_delta", None, None, "retainer", 1_200_000, "Monthly."),
        )
        for key, company, opportunity, proposal, kind, value, terms in agreements:
            self.add(
                "commercial.agreements",
                {
                    "id": s[key],
                    "name": f"Agreement {key}",
                    "company_id": s[company],
                    "legal_entity_id": self.i["le"],
                    "opportunity_id": s[opportunity] if opportunity else None,
                    "proposal_id": s[proposal] if proposal else None,
                    "owner_membership_id": m["lead"],
                    "type": kind,
                    "currency": "EGP",
                    "value_minor": value,
                    "start_date": "2026-04-01",
                    "end_date": "2027-03-31",
                    "renewal_date": "2027-03-01",
                    "payment_terms_text": terms,
                    "services": ["Social media"],
                    "status": "active",
                    "notes": None,
                    "created_at": "2026-04-01T08:00:00Z",
                },
                "client_contracts",
                key,
            )
        for n in (1, 2):
            self.add(
                "commercial.billing_schedule_items",
                {
                    "id": str(uuid7()),
                    "agreement_id": s["ag_nile"],
                    "sequence": n,
                    "percent": 50,
                    "amount_minor": 2_500_000,
                    "trigger": "approval" if n == 1 else "delivery",
                    "status": "legacy_unknown",
                },
            )

    def _work(self) -> None:
        """Projects, tasks, deliverables, campaigns and time, with the legacy's usual flaws: a member listed twice, a
        deadline before the start, an agreement of another client, work waiting for review, a review by the
        contributor, a deliverable kind with no type, an active campaign past its end, time logged twice on a day."""
        s, p = self.s, self.p
        w = self.w = ids(
            "tpl",
            "dt_design",
            "pj_nile",
            "pj_delta",
            "pj_internal",
            "pj_blank",
            "pm_member",
            "pm_lead",
            "pm_twice",
            "pm_nobody",
            "ms_done",
            "ms_open",
            "ms_blank",
            "rk_open",
            "rk_mitigated",
            "tk_done",
            "tk_review",
            "tk_blocked",
            "tk_nobody",
            "tk_internal",
            "tk_delta",
            "tk_blank",
            "dep_ok",
            "dep_cross",
            "dv_review",
            "dv_approved",
            "dv_changes",
            "dv_unknown",
            "dv_blank",
            "rv_old",
            "rv_last",
            "rv_self",
            "cp_nile",
            "cp_old",
            "cp_blank",
            "ts_member",
            "ts_lead",
            "ts_nobody",
            "te_1",
            "te_2",
            "te_3",
            "te_4",
            "te_5",
            "te_6",
        )
        stranger = str(uuid7())  # a profile the interchange does not have
        self.add(
            "delivery.project_templates",
            {
                "id": w["tpl"],
                "name_en": "Social Media Management",
                "milestones": ["Strategy", "Production"],
                "description_en": "Content and community",
            },
            "project_templates",
            1,
        )
        self.add("delivery.deliverable_types", {"id": w["dt_design"], "name_en": "Design draft",
                                                 "required_fields": ["Design rationale", "Brief compliance"]},
                 "delivery_workflows", 1)  # fmt: skip
        projects = (
            ("pj_nile", s["c_nile"], s["ag_nile"], "lead", "active", "2026-08-20", "2026-12-18", 10_500_000),
            ("pj_delta", s["c_delta"], s["ag_nile"], "member", "completed", "2026-09-01", "2026-08-01", 2_000_000),
            ("pj_internal", None, None, None, "on_hold", "2026-10-01", None, 0),
            ("pj_blank", s["c_blank"], None, "lead", "active", "2026-07-01", "2026-12-31", 300_000),
        )
        for key, company, agreement, manager, status, start, deadline, budget in projects:
            self.add("delivery.projects", {
                "id": w[key], "name": f"Project {key}", "company_id": company, "agreement_id": agreement,
                "manager_profile_id": p[manager] if manager else None, "template_id": None, "start_date": start,
                "deadline": deadline, "budget_minor": budget, "currency": "EGP", "estimated_minutes": 10_800,
                "status": status, "priority": "high", "notes": "Fees exclude media.", "results": None,
                "created_at": f"{start}T08:00:00Z",
            }, "projects", key)  # fmt: skip
        members = (
            ("pm_member", "pj_nile", p["member"]),
            ("pm_lead", "pj_nile", p["lead"]),
            ("pm_twice", "pj_nile", p["member"]),
            ("pm_nobody", "pj_nile", stranger),
        )
        for key, of, profile in members:
            self.add("delivery.project_members", {
                "id": w[key], "project_id": w[of], "employee_profile_id": profile, "responsibility": "Designer",
                "capabilities": ["campaigns"],
            }, "project_members", key)  # fmt: skip
        for key, of, status in (("ms_done", "pj_nile", "completed"), ("ms_open", "pj_nile", "in progress"),
                                ("ms_blank", "pj_blank", "completed")):  # fmt: skip
            self.add("delivery.milestones", {"id": w[key], "project_id": w[of], "title": f"Milestone {key}",
                                              "due": "2026-09-24", "status": status}, "milestones", key)  # fmt: skip
        for key, owner, severity, status in (("rk_open", "hr", "critical", "open"),
                                             ("rk_mitigated", "lead", "medium", "mitigated")):  # fmt: skip
            self.add(
                "delivery.risks",
                {
                    "id": w[key],
                    "project_id": w["pj_nile"],
                    "title": f"Risk {key}",
                    "severity": severity,
                    "mitigation": "Weekly check-in.",
                    "owner_profile_id": p[owner],
                    "status": status,
                },
                "project_risks",
                key,
            )
        tasks = (
            ("tk_done", "pj_nile", "member", "done", None),
            ("tk_review", "pj_nile", "member", "in_review", None),
            ("tk_blocked", "pj_nile", "lead", "blocked", "Client review moved by two working days."),
            ("tk_nobody", "pj_nile", None, "todo", None),
            ("tk_internal", None, "member", "todo", None),
            ("tk_delta", "pj_delta", "member", "done", None),
            ("tk_blank", "pj_blank", "lead", "todo", None),
        )
        for key, project, assignee, status, delay in tasks:
            self.add("delivery.tasks", {
                "id": w[key], "project_id": w[project] if project else None, "title": f"Task {key}",
                "assignee_profile_id": p[assignee] if assignee else None, "assigned_by_profile_id": p["lead"],
                "team_id": self.i["t_design"], "department_id": self.i["d_creative"], "due_date": "2026-11-02",
                "estimate_minutes": 360, "legacy_actual_minutes": 420, "priority": "urgent", "complexity": 2,
                "quality_score": 90.0, "approved": False, "delay_context": delay, "required_skills": [],
                "status": status,
            }, "tasks", key)  # fmt: skip
        for key, after, before in (("dep_ok", "tk_review", "tk_done"), ("dep_cross", "tk_review", "tk_delta")):
            self.add("delivery.task_dependencies", {"id": w[key], "task_id": w[after], "depends_on_task_id": w[before]})
        deliverables = (
            ("dv_review", "pj_nile", "tk_review", "Design draft", "member", "in_review"),
            ("dv_approved", "pj_nile", "tk_done", "Design draft", "member", "approved_internal"),
            ("dv_changes", "pj_nile", None, "design draft", "lead", "changes_requested"),
            ("dv_unknown", "pj_nile", None, "Podcast", None, "draft"),
            ("dv_blank", "pj_blank", None, "Design draft", "lead", "draft"),
        )
        for key, project, task, kind, contributor, status in deliverables:
            self.add("delivery.deliverables", {
                "id": w[key], "project_id": w[project], "task_id": w[task] if task else None, "type_name": kind,
                "title": f"Deliverable {key}", "contributor_profile_id": p[contributor] if contributor else None,
                "brief": "Complete the approved asset.", "asset_url": f"https://assets.example/{key}",
                "publish_at": "2026-11-25T15:00", "quality_score": None, "version": 1, "revisions": 0,
                "content_data": {"Design rationale": "Bold.", "Revision notes": "None yet."}, "status": status,
                "created_at": "2026-11-10T08:00:00Z",
            }, "deliverables", key)  # fmt: skip
        reviews = (
            ("rv_old", "dv_approved", "member", "2026-11-17T08:00:00Z"),
            ("rv_last", "dv_approved", "lead", "2026-11-18T08:00:00Z"),
            ("rv_self", "dv_changes", "lead", "2026-11-18T08:00:00Z"),
        )
        for key, deliverable, reviewer, when in reviews:
            self.add("delivery.deliverable_reviews", {
                "id": w[key], "deliverable_id": w[deliverable], "reviewer_profile_id": p[reviewer],
                "decision": "Revision Required" if key == "rv_self" else "Approved", "comment": f"Reviewed ({key}).",
                "quality_score": 91.0, "created_at": when,
            }, "deliverable_reviews", key)  # fmt: skip
        campaigns = (
            ("cp_nile", s["c_nile"], "pj_nile", "2026-12-18", 2_100_000),
            ("cp_old", s["c_delta"], None, "2026-11-01", 500_000),
            ("cp_blank", s["c_blank"], None, "2026-12-31", 100_000),
        )
        for key, company, project, end, spend in campaigns:
            self.add("results.campaigns", {
                "id": w[key], "company_id": company, "project_id": w[project] if project else None,
                "name": f"Campaign {key}", "channel": "Instagram", "objective": "Qualified reach",
                "start_date": "2026-08-20", "end_date": end, "currency": "EGP", "media_budget_minor": 3_500_000,
                "media_spend_minor": spend, "legacy_metrics": {"clicks": 4200}, "status": "active",
                "extension_reason": None,
            }, "campaigns", key)  # fmt: skip
        for key, profile in (("ts_member", p["member"]), ("ts_lead", p["lead"]), ("ts_nobody", stranger)):
            self.add("resourcing.timesheets", {
                "id": w[key], "employee_profile_id": profile, "week_start": "2026-11-15", "status": "approved",
                "approved_by_profile_id": None,
                "approval_note": "Legacy import: no timesheet approval existed; locked as historical record",
            })  # fmt: skip
        entries = (
            ("te_1", "ts_member", p["member"], "tk_done", "2026-11-16", 180),
            ("te_2", "ts_member", p["member"], "tk_done", "2026-11-16", 60),  # the same day: added to te_1
            ("te_3", "ts_member", p["member"], "tk_delta", "2026-11-17", 120),  # billable on a project that is not
            ("te_4", "ts_lead", p["lead"], "tk_blank", "2026-11-16", 90),  # its task is kept aside
            ("te_5", "ts_lead", p["lead"], "tk_blocked", "2026-11-17", 1_500),  # more than a day
            ("te_6", "ts_nobody", stranger, "tk_done", "2026-11-16", 30),  # nobody imported to give it to
        )
        for key, sheet, profile, task, day, minutes in entries:
            self.add("resourcing.time_entries", {
                "id": w[key], "timesheet_id": w[sheet], "employee_profile_id": profile, "task_id": w[task],
                "project_id": None, "work_date": day, "minutes": minutes, "billable": True, "billable_inferred": True,
                "notes": f"Work {key}.",
            }, "time_records", key)  # fmt: skip

    def _money(self) -> None:
        """Invoices, payments and project costs, with the legacy's usual flaws: a number used twice, an invoice in a
        currency with no exchange rate, a payment with no reference and one repeating another's, a payment of a client
        that was not imported, an allocation to an invoice kept aside."""
        s = self.s
        f = self.f = ids("inv_paid", "inv_void", "inv_draft", "inv_twice", "inv_usd", "pay_1", "pay_blank_ref",
                         "pay_same_ref", "pay_nobody", "pay_delta", "al_paid", "al_twice", "cost")  # fmt: skip
        invoices = (
            ("inv_paid", "ag_nile", "c_nile", "INV-001", "issued", "2026-05-01", "EGP", 2_500_000),
            ("inv_void", "ag_nile", "c_nile", "INV-002", "void", "2026-05-10", "EGP", 1_000_000),
            ("inv_draft", "ag_nile", "c_nile", "", "draft", None, "EGP", 400_000),
            ("inv_twice", "ag_nile", "c_nile", "INV-001", "issued", "2026-06-01", "EGP", 300_000),
            ("inv_usd", "ag_delta", "c_delta", "INV-003", "issued", "2026-06-01", "USD", 50_000),
        )
        for key, agreement, company, number, status, issued, currency, total in invoices:
            self.add("finance.invoices", {
                "id": f[key], "legal_entity_id": self.i["le"], "company_id": s[company], "agreement_id": s[agreement],
                "number": number, "series": "LEGACY", "issue_date": issued,
                "due_date": "2026-06-30" if issued else None, "currency": currency, "status": status,
                "total_minor": total, "tax_minor": None,
                "einvoice_status": "not_applicable_legacy", "notes": "Sent by courier." if key == "inv_paid" else None,
            }, "invoices", key)  # fmt: skip
            self.add("finance.invoice_lines", {
                "id": str(uuid7()), "invoice_id": f[key], "source_type": "legacy",
                "description_en": f"Legacy invoice amount — Agreement {agreement}", "quantity": 1,
                "unit_price_minor": total, "tax_code": "LEGACY_UNSPECIFIED", "total_minor": total,
            })  # fmt: skip
        payments = (
            ("pay_1", "ag_nile", "c_nile", 2_500_000, "TRX-1", "2026-05-20"),
            ("pay_blank_ref", "ag_nile", "c_nile", 1_000_000, "", "2026-06-05"),
            ("pay_same_ref", "ag_nile", "c_nile", 300_000, "TRX-1", "2026-06-10"),
            ("pay_nobody", "ag_nile", "c_blank", 100_000, "TRX-9", "2026-06-11"),
            ("pay_delta", "ag_delta", "c_delta", 600_000, "TRX-1", "2026-06-12"),
        )
        for key, agreement, company, amount, reference, day in payments:
            self.add("finance.payments", {
                "id": f[key], "company_id": s[company], "agreement_id": s[agreement], "amount_minor": amount,
                "currency": "EGP", "received_date": day, "reference": reference, "notes": "First installment.",
            }, "payments", key)  # fmt: skip
        for key, payment, invoice, amount in (("al_paid", "pay_1", "inv_paid", 2_500_000),
                                              ("al_twice", "pay_same_ref", "inv_twice", 300_000)):  # fmt: skip
            self.add("finance.payment_allocations", {
                "id": f[key], "payment_id": f[payment], "invoice_id": f[invoice], "amount_minor": amount,
            })  # fmt: skip
        self.add("finance.project_costs", {
            "id": f["cost"], "project_id": self.w["pj_nile"], "title": "External production", "kind":
            "external_production", "amount_minor": 583_333, "currency": "EGP", "cost_date": "2026-11-08",
            "reason": "Approved vendor cost.",
        }, "project_costs", "cost")  # fmt: skip

    def write(self, *, failed_check: bool = False, tamper: bool = False, version: str = "1.0") -> Path:
        files: dict[str, bytes] = {}
        for entity, rows in self.entities.items():
            files[f"entities/{entity}.ndjson"] = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode()
        for table, rows in self.archives.items():
            tagged = [{**r, "_classification": "restricted" if table == "payroll" else "internal"} for r in rows]
            files[f"archive/{table}.ndjson"] = "".join(json.dumps(r, sort_keys=True) + "\n" for r in tagged).encode()
        external = [
            {
                "entity": e,
                "id": r["id"],
                "legacy_id": r["legacy"]["id"],
                "table": r["legacy"]["table"],
                "source": "legacy_northstar",
            }
            for e, rows in self.entities.items()
            for r in rows
            if "legacy" in r
        ]
        files["external_ids.ndjson"] = "".join(json.dumps(x, sort_keys=True) + "\n" for x in external).encode()
        files["review.ndjson"] = (
            json.dumps(
                {
                    "entity": "iam.legal_entities",
                    "id": self.i["le"],
                    "kind": "needs_input",
                    "detail": "tax registration required",
                }
            )
            + "\n"
        ).encode()
        self.root.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(data)
        pay = sum(r["amount_minor"] for r in self.entities["people.compensation_records"])
        agreed: dict[str, int] = {}
        for a in self.entities.get("commercial.agreements", []):
            agreed[a["currency"]] = agreed.get(a["currency"], 0) + a["value_minor"]
        minutes = sum(e["minutes"] for e in self.entities.get("resourcing.time_entries", []))
        budgets = sum(pj["budget_minor"] for pj in self.entities.get("delivery.projects", []))
        spend = sum(c["media_spend_minor"] for c in self.entities.get("results.campaigns", []))
        schedules: dict[str, int] = {}
        for b in self.entities.get("commercial.billing_schedule_items", []):
            schedules[b["agreement_id"]] = schedules.get(b["agreement_id"], 0) + b["amount_minor"]
        values = {a["id"]: a["value_minor"] for a in self.entities.get("commercial.agreements", [])}
        scheduled = {a: values[a] for a in schedules}

        def by_currency(entity: str, amount: str) -> dict[str, int]:
            out: dict[str, int] = {}
            for r in self.entities.get(entity, []):
                out[r["currency"]] = out.get(r["currency"], 0) + r[amount]
            return dict(sorted(out.items()))

        paid, invoiced = by_currency("finance.payments", "amount_minor"), by_currency("finance.invoices", "total_minor")
        checks = [{"check": f"check {n + 1}", "status": "PASS", "detail": ""} for n in range(CHECKS)]
        if failed_check:
            checks[3]["status"] = "FAIL"
        report = {
            "summary": {"passed": CHECKS - failed_check, "failed": int(failed_check)},
            "checks": checks,
            "reconciliation": [
                {"item": PROFILES_ITEM, "source": 5, "migrated": 5, "status": "PASS"},
                {"item": LOGINS_ITEM, "source": 6, "migrated": 6, "status": "PASS"},
                {"item": PAY_ITEM, "source": pay, "migrated": pay, "status": "PASS"},
                {"item": AGREEMENTS_ITEM, "source": agreed, "migrated": agreed, "status": "PASS"},
                {"item": TIME_ITEM, "source": minutes, "migrated": minutes, "status": "PASS"},
                {"item": BUDGETS_ITEM, "source": budgets, "migrated": budgets, "status": "PASS"},
                {"item": MEDIA_ITEM, "source": spend, "migrated": spend, "status": "PASS"},
                {"item": SCHEDULES_ITEM, "source": scheduled, "migrated": schedules, "status": "PASS"},
                {"item": PAYMENTS_ITEM, "source": paid, "migrated": paid, "status": "PASS"},
                {"item": INVOICES_ITEM, "source": invoiced, "migrated": invoiced, "status": "PASS"},
            ],
        }
        (self.root / "reconciliation.json").write_text(json.dumps(report))
        manifest = {
            "format_version": version,
            "tenant_slug": "cairo-media",
            "organization_id": self.org,
            "migration_date": "2026-12-09",
            "source_sha256": "ab" * 32,
            "entity_counts": {e: len(r) for e, r in self.entities.items()},
            "files": {name: sha256(data) for name, data in files.items()},
        }
        (self.root / "manifest.json").write_text(json.dumps(manifest))
        if tamper:
            path = self.root / "entities/people.compensation_records.ndjson"
            path.write_text(path.read_text().replace("9000000", "9900000"))
        return self.root


def imported(legacy: Legacy, **options: Any) -> importer.Outcome:
    return importer.run(legacy.write(), signed_off_by=SIGNED, **options)
