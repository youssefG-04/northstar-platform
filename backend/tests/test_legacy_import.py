"""S1.12 part 5a: importing an organization from the legacy platform (FR-MIG-01, N-24; ADR-0051).

The migration toolkit's interchange output is loaded into a new organization in one transaction: the organization,
its legal entity and work week, its people with their roles, the organization tree, catalogues, profiles, pay and
leave, as they were. Everything Northstar has nowhere for yet is kept aside (restricted records encrypted). Nothing is
read unless every file matches the manifest, the validator passed all 25 checks and the review queue was signed
off; after loading, the reconciliation is checked again and any difference rolls the whole import back.

The interchange here is built by the test, in the toolkit's format (docs/migration/tools/transform.py)."""

import json
import re
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client

from contexts.iam.models import Identity, Membership, MembershipClassGrant, MembershipRole
from contexts.migration.application import importer
from contexts.migration.domain.interchange import CHECKS, LOGINS_ITEM, PAY_ITEM, PROFILES_ITEM, InterchangeError, sha256
from contexts.migration.models import ExternalId, HeldRecord, LegacyImport
from contexts.org.models import OrgUnit, UnitLeadership, UnitMembership
from contexts.people.application import legacy as people_legacy
from contexts.people.models import (
    Compensation,
    EmployeeProfile,
    LeaveLedgerEntry,
    LeaveRequest,
    LeaveType,
    ProfileSkill,
    WorkWeekPolicy,
)
from contexts.tenancy import services as tenancy
from kernel import fieldcrypt
from kernel.ids import uuid7
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import make_identity, sign_in

pytestmark = pytest.mark.django_db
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
        for k in (1, 2):
            self.add("crm.companies", {"id": str(uuid7()), "name_en": f"Client {k}", "status": "client"}, "accounts", k)
        self.archives["payroll"] = [
            {"id": 1, "employee_id": 4, "net_cents": 2_400_000, "month": "2026-10"},
            {"id": 2, "employee_id": 3, "net_cents": 3_600_000, "month": "2026-10"},
        ]
        self.archives["announcements"] = [{"id": 1, "title": "Office closed on Thursday"}]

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


@pytest.fixture
def legacy(tmp_path: Path) -> Legacy:
    return Legacy(tmp_path / "interchange")


def imported(legacy: Legacy, **options: Any) -> importer.Outcome:
    return importer.run(legacy.write(), signed_off_by=SIGNED, **options)


def test_FR_MIG_01_a_legacy_agency_becomes_a_new_organization(legacy: Legacy) -> None:
    outcome = imported(legacy)
    assert outcome.reconciled, outcome.reconciliation
    assert outcome.name == "Cairo Media"
    org, m, p, i = uuid.UUID(legacy.org), legacy.m, legacy.p, legacy.i
    with tenant_context(org):
        # people: every login is a membership; the ended employee's is closed; roles and extra classes mapped
        members = {str(x.id): x for x in Membership.objects.select_related("identity")}
        assert set(members) == set(m.values())
        assert members[m["gone"]].status == "left"
        assert {k for k, v in m.items() if members[v].status == "active"} == {"owner", "hr", "lead", "member", "admin"}
        roles = {str(r.membership_id): r.template.key for r in MembershipRole.objects.select_related("template")}
        assert [roles[m[k]] for k in ("owner", "hr", "lead", "member", "admin")] == [
            "owner",
            "hr_manager",
            "team_lead",
            "team_member",
            "agency_admin",
        ]
        grants = MembershipClassGrant.objects.filter(membership_id=m["member"])  # a class the role lacks
        assert [g.data_class for g in grants] == ["PERS"]
        owner = members[m["owner"]].identity
        assert not owner.has_usable_password()  # no legacy password is carried over
        assert owner.name == "Owner Person"
        # the tree: departments and teams, the Sales Department, homes and leaders
        units = {str(u.id): u for u in OrgUnit.objects.all()}
        assert units[i["t_design"]].parent_id == uuid.UUID(i["d_creative"])
        assert units[i["d_sales"]].function == "sales"
        homes = {str(x.membership_id): str(x.unit_id) for x in UnitMembership.objects.all()}
        assert homes[m["member"]] == i["t_design"]
        assert m["gone"] not in homes
        assert (i["t_design"], m["lead"]) in {
            (str(x.unit_id), str(x.membership_id)) for x in UnitLeadership.objects.all()
        }
        # profiles and pay, as they were
        member = EmployeeProfile.objects.get(membership_id=m["member"])
        assert (member.work_mode, str(member.manager_id), str(member.seniority_id)) == (
            "hybrid",
            m["lead"],
            i["sen_jr"],
        )
        assert (member.work_phone, member.personal_phone[:3]) == ("", "+20")  # one legacy phone, kept personal
        assert sum(c.amount_minor for c in Compensation.objects.all()) == 21_800_000
        assert ProfileSkill.objects.get(profile_id=uuid.UUID(p["member"])).level == 4
        # leave: three day types (emergency counts against annual), approved and rejected requests, the balances
        types = {t.name_en: t for t in LeaveType.objects.all()}
        assert set(types) == {"Annual leave", "Sick leave", "Emergency leave"}
        assert types["Emergency leave"].deducts_from_id == types["Annual leave"].id
        assert types["Sick leave"].sensitive
        assert {t.counts for t in types.values()} == {"working"}
        assert {str(r.id) for r in LeaveRequest.objects.all()} == {i["r_approved"], i["r_emergency"], i["r_rejected"]}
        balance = sum(e.units for e in LeaveLedgerEntry.objects.filter(membership_id=m["member"], year=2026))
        assert balance == Decimal("18.0")
        assert {e.leave_type_id for e in LeaveLedgerEntry.objects.all()} == {types["Annual leave"].id}
        week = WorkWeekPolicy.objects.get()
        assert (sorted(week.days), week.minutes_per_day) == ([0, 1, 2, 3, 6], 480)
        # kept aside: whatever Northstar has nowhere for yet, and the archives; restricted ones encrypted
        held: dict[str, list[HeldRecord]] = {}
        for h in HeldRecord.objects.all():
            held.setdefault(h.entity, []).append(h)
        assert {e: len(v) for e, v in held.items()} == {
            "archive:announcements": 1,
            "archive:payroll": 2,
            "crm.companies": 2,
            "people.employment_terms": 1,
            "people.leave_requests": 1,
            "people.leave_types": 1,
            "people.personal_details": 1,
            "people.skill_assessments": 1,
            "tenancy.policies": 1,
        }
        payroll = held["archive:payroll"][0]
        assert payroll.restricted
        assert "net_cents" not in payroll.payload
        context = f"{org}:migration_heldrecord:{payroll.id}:payload"
        assert json.loads(fieldcrypt.decrypt(payroll.payload, context))["month"] == "2026-10"
        assert held["people.personal_details"][0].restricted
        assert json.loads(held["crm.companies"][0].payload)["name_en"].startswith("Client")
        assert ExternalId.objects.filter(legacy_table="employees").count() == 5
        record = LegacyImport.objects.get()
        assert record.signed_off_by == SIGNED
        assert {r["source"] for r in record.review} == {"interchange", "importer"}
        assert any("ask again" in r["detail"] for r in record.review)
        assert AuditEvent.objects.filter(action="legacy_import.completed", target_id=str(record.id)).exists()


def test_FR_MIG_01_imported_people_read_their_own_records(legacy: Legacy) -> None:
    imported(legacy)
    org = uuid.UUID(legacy.org)
    member = Identity.objects.get(email="member@cairo.test")
    client = sign_in(Client(), member, uuid.UUID(legacy.m["member"]), org)
    balances = {b["name_en"]: Decimal(b["available"]) for b in client.get("/api/v1/leave/balances?year=2026").json()}
    assert balances["Annual leave"] == 18
    owner = Identity.objects.get(email="owner@cairo.test")
    as_owner = sign_in(Client(), owner, uuid.UUID(legacy.m["owner"]), org)
    assert as_owner.get("/api/v1/people").json()["code"] == "auth.mfa_required"  # the Owner enrols MFA first


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"failed_check": True}, "did not pass all 25 checks"),
        ({"tamper": True}, "does not match the manifest"),
        ({"version": "2.0"}, "format_version"),
    ],
)
def test_N_24_only_a_validated_untouched_interchange_is_read(
    legacy: Legacy, change: dict[str, Any], message: str
) -> None:
    with pytest.raises(InterchangeError, match=message):
        importer.run(legacy.write(**change), signed_off_by=SIGNED)
    assert not tenancy.exists(uuid.UUID(legacy.org))


def test_N_24_the_review_queue_must_be_signed_off_and_the_organization_new(legacy: Legacy) -> None:
    with pytest.raises(InterchangeError, match="signed off"):
        importer.run(legacy.write(), signed_off_by=" ")
    imported(legacy)
    with pytest.raises(InterchangeError, match="already exists"):
        imported(legacy)


def test_a_dry_run_or_a_failed_reconciliation_keeps_nothing(legacy: Legacy, monkeypatch: pytest.MonkeyPatch) -> None:
    outcome = imported(legacy, dry_run=True)
    assert (outcome.dry_run, outcome.reconciled) == (True, True)
    assert not tenancy.exists(uuid.UUID(legacy.org))
    assert not Identity.objects.filter(email="owner@cairo.test").exists()

    real = people_legacy.totals
    monkeypatch.setattr(
        people_legacy, "totals", lambda: people_legacy.Totals(real().profiles, 1, real().balances)
    )  # a load that lost pay
    with pytest.raises(importer.ReconciliationFailed) as failed:
        imported(legacy)
    assert [r["item"] for r in failed.value.outcome.reconciliation if r["status"] == "FAIL"] == [PAY_ITEM]
    assert not tenancy.exists(uuid.UUID(legacy.org))


def test_seats_an_owner_and_existing_identities(legacy: Legacy) -> None:
    someone = make_identity("member@cairo.test")
    path = legacy.write()
    with pytest.raises(CommandError, match="5 current people but the plan has 2 seats"):
        call_command("import_legacy", str(path), "--signed-off-by", SIGNED, "--seats", "2")
    report = path.parent / "outcome.json"
    call_command("import_legacy", str(path), "--signed-off-by", SIGNED, "--seats", "10", "--report", str(report))
    body = json.loads(report.read_text())
    assert all(r["status"] == "PASS" for r in body["reconciliation"])
    someone.refresh_from_db()
    assert someone.has_usable_password()  # an existing identity keeps its own password
    with tenant_context(uuid.UUID(legacy.org)):
        assert Membership.objects.get(id=legacy.m["member"]).identity_id == someone.id


def test_an_organization_needs_a_current_owner(tmp_path: Path) -> None:
    legacy = Legacy(tmp_path / "interchange")
    for row in legacy.entities["iam.membership_roles"]:
        if row["role_template"] == "organization_owner":
            row["role_template"] = "executive"
    with pytest.raises(InterchangeError, match="no current legacy owner"):
        importer.run(legacy.write(), signed_off_by=SIGNED)


def test_FR_MIG_01_imported_people_set_their_own_password(legacy: Legacy) -> None:
    """No legacy password is carried over and no e-mail address is taken as verified (MIGRATION_STRATEGY §7): a person
    asks for a new password ("Forgot password"), then confirms the address the first time they sign in."""
    imported(legacy)
    auth, email, chosen = "/_allauth/browser/v1/auth", "member@cairo.test", "Papyrus-lantern-2027!"

    def post(client: Client, path: str, body: dict[str, str]) -> Any:
        return client.post(f"{auth}/{path}", body, content_type="application/json")

    def key(page: str) -> str:
        found = re.search(rf"/account/{page}/(\S+)", str(mail.outbox[-1].body))
        assert found, mail.outbox[-1].body
        return unquote(found.group(1))

    assert post(Client(), "password/request", {"email": email}).status_code == 200
    reset = post(Client(), "password/reset", {"key": key("password/reset"), "password": chosen})
    assert reset.status_code in (200, 401), reset.content
    client = Client()
    first = post(client, "login", {"email": email, "password": chosen})
    assert first.status_code == 401
    assert {"id": "verify_email", "is_pending": True} in first.json()["data"]["flows"]
    verified = post(client, "email/verify", {"key": key("verify-email")})
    assert {"id": "verify_email", "is_pending": True} not in verified.json()["data"]["flows"]
    signed_in = post(Client(), "login", {"email": email, "password": chosen})
    assert signed_in.status_code == 200, signed_in.content
    assert signed_in.json()["meta"]["is_authenticated"]
