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
from contexts.migration.domain.interchange import PAY_ITEM, InterchangeError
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
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.legacy_interchange import SIGNED, Legacy, imported
from tests.support import make_identity, sign_in

pytestmark = pytest.mark.django_db


@pytest.fixture
def legacy(tmp_path: Path) -> Legacy:
    return Legacy(tmp_path / "interchange")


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
            "crm.activities": 1,
            "crm.companies": 1,
            "crm.contacts": 1,
            "delivery.deliverable_reviews": 3,
            "delivery.deliverables": 1,
            "delivery.milestones": 1,
            "delivery.project_budgets": 3,
            "delivery.project_members": 2,
            "delivery.projects": 1,
            "delivery.task_dependencies": 1,
            "delivery.tasks": 1,
            "finance.invoice_lines": 2,
            "finance.invoices": 2,
            "finance.payment_allocations": 1,
            "finance.payments": 1,
            "finance.project_costs": 1,
            "people.employment_terms": 1,
            "people.leave_requests": 1,
            "people.leave_types": 1,
            "people.personal_details": 1,
            "people.skill_assessments": 1,
            "resourcing.time_entries": 3,
            "resourcing.timesheets": 1,
            "results.campaign_results": 2,
            "results.campaigns": 1,
            "tenancy.policies": 1,
        }
        payroll = held["archive:payroll"][0]
        assert payroll.restricted
        assert "net_cents" not in payroll.payload
        context = f"{org}:migration_heldrecord:{payroll.id}:payload"
        assert json.loads(fieldcrypt.decrypt(payroll.payload, context))["month"] == "2026-10"
        assert held["people.personal_details"][0].restricted
        assert json.loads(held["crm.companies"][0].payload)["name_en"] == ""  # no name: kept aside (part 5b)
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
