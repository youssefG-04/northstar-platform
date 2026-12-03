"""S1.1 People: profiles and masking (ST-AUTHZ-05), encrypted identity numbers (ADR-0031), reporting lines, skills,
compensation (COMP), the working calendar (N-21) and the organization structure beyond sales (people.structure)."""

import json
from datetime import UTC, date, datetime
from typing import Any

import pytest
from django.db import connection
from django.test import Client

from contexts.people.application import calendar
from contexts.people.domain.calendar import WorkWeek, working_minutes
from contexts.people.domain.reporting import ReportingError, check_manager
from contexts.people.models import EmployeeProfile
from kernel import clock, fieldcrypt
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, add_member, build_world, problem_code, sign_in, sign_in_as

pytestmark = pytest.mark.django_db
PERSONAL = {"birth_date", "personal_email", "personal_phone", "address", "emergency_contact_name",
            "emergency_contact_phone", "national_id", "passport_number"}  # fmt: skip


def send(client: Client, method: str, path: str, body: dict[str, Any] | None = None, lock: int | None = None) -> Any:
    headers = {"If-Match": f'"{lock}"'} if lock is not None else None
    data = json.dumps(body) if body is not None else ""
    return client.generic(method, path, data, content_type="application/json", headers=headers)


@pytest.fixture
def world() -> World:
    return build_world("People")


@pytest.fixture
def hr(world: World) -> Client:
    client, _ = sign_in_as(world, "hr_manager")
    return client


def profile_path(world: World) -> str:
    return f"/api/v1/people/{world.member_membership_id}"


def fill_personal(hr: Client, world: World, **extra: Any) -> dict[str, Any]:
    current = hr.get(profile_path(world)).json()
    body = {"birth_date": "1994-03-21", "personal_phone": "+20 100 000 0001", "address": "Zamalek, Cairo",
            "national_id": "29403210101234", "passport_number": "A12345678", **extra}  # fmt: skip
    response = send(hr, "PATCH", profile_path(world), body, current["version"])
    assert response.status_code == 200, response.content
    return dict(response.json())


# ST-AUTHZ-05: masking ----------------------------------------------------------------------------------------------


def test_ST_AUTHZ_05_personal_fields_are_omitted_without_PERS_in_details_and_lists(hr: Client, world: World) -> None:
    filled = fill_personal(hr, world)
    assert filled["national_id"] == "29403210101234"  # HR holds PERS
    assert filled["personal_visible"] is True
    owner, _ = sign_in_as(world, "owner")  # reads every profile, without PERS
    seen = owner.get(profile_path(world)).json()
    assert PERSONAL.isdisjoint(seen)  # omitted, not null
    assert seen["personal_visible"] is False
    member = sign_in(Client(), world.member, world.member_membership_id, world.organization_id)
    own = member.get(profile_path(world)).json()  # one's own profile, still without PERS
    assert PERSONAL.isdisjoint(own)
    for client in (owner, hr):
        listed = client.get("/api/v1/people").content.decode()
        for secret in ("29403210101234", "A12345678", "Zamalek", "1994-03-21"):
            assert secret not in listed
    assert hr.get(profile_path(world))["Cache-Control"] == "private, no-store"


def test_writing_personal_data_needs_the_class_and_the_permission(world: World) -> None:
    admin, _ = sign_in_as(world, "agency_admin")  # no profile-manage permission
    current = admin.get(profile_path(world)).json()
    response = send(admin, "PATCH", profile_path(world), {"national_id": "29403210101234"}, current["version"])
    assert (response.status_code, problem_code(response)) == (403, "policy.forbidden")


# ADR-0031: identity numbers encrypted at rest -----------------------------------------------------------------------


def test_identity_numbers_are_encrypted_bound_to_their_row_and_never_audited(hr: Client, world: World) -> None:
    fill_personal(hr, world)
    with tenant_context(world.organization_id):
        profile = EmployeeProfile.objects.get(membership_id=world.member_membership_id)
        with connection.cursor() as cursor:
            cursor.execute("SELECT t::text FROM people_employeeprofile t WHERE id = %s", [profile.id])
            raw_row = cursor.fetchone()[0]
        events = list(AuditEvent.objects.filter(target_id=str(profile.id)).values_list("action", "changes"))
    assert "29403210101234" not in raw_row
    assert "A12345678" not in raw_row
    assert profile.national_id_encrypted.startswith("v1.")
    assert len(profile.national_id_index) == 64
    other = f"{world.organization_id}:employee_profile:{world.owner_membership_id}:national_id"
    with pytest.raises(fieldcrypt.FieldCryptoError):
        fieldcrypt.decrypt(profile.national_id_encrypted, other)  # bound to its own row and field
    updated = [changes for action, changes in events if action == "people.profile.updated"]
    assert updated
    assert "national_id" in updated[0]["fields"]
    assert "29403210101234" not in json.dumps(updated)  # field names only, never values
    hr.get(profile_path(world))
    with tenant_context(world.organization_id):
        assert AuditEvent.objects.filter(action="people.profile.identity_viewed", target_id=str(profile.id)).exists()


def test_a_national_id_is_unique_in_the_organization_whatever_its_format(hr: Client, world: World) -> None:
    fill_personal(hr, world)
    other = world.co_owner_membership_id
    current = hr.get(f"/api/v1/people/{other}").json()
    duplicate = send(hr, "PATCH", f"/api/v1/people/{other}", {"national_id": "2940 3210 1012 34"}, current["version"])
    assert (duplicate.status_code, problem_code(duplicate)) == (409, "conflict.duplicate")
    assert duplicate.json()["errors"] == [{"field": "national_id", "code": "duplicate"}]  # never names the holder
    arabic = send(hr, "PATCH", f"/api/v1/people/{other}", {"national_id": "٢٩٤٠٣٢١٠١٠١٢٣٤"}, current["version"])
    assert problem_code(arabic) == "conflict.duplicate"  # Arabic-Indic digits normalize to the same number


def test_field_encryption_rotates_keys_and_rejects_tampering(settings: Any) -> None:
    import base64

    old = base64.urlsafe_b64encode(b"o" * 32).decode()
    new = base64.urlsafe_b64encode(b"n" * 32).decode()
    settings.NS_FIELD_KEYS = f"old:{old}"
    token = fieldcrypt.encrypt("A12345678", "ctx")
    settings.NS_FIELD_KEYS = f"new:{new},old:{old}"  # rotation: the new key encrypts, the old one still decrypts
    assert fieldcrypt.decrypt(token, "ctx") == "A12345678"
    assert fieldcrypt.encrypt("x", "ctx").startswith("v1.new.")
    tampered = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]
    with pytest.raises(fieldcrypt.FieldCryptoError):
        fieldcrypt.decrypt(tampered, "ctx")
    settings.NS_FIELD_KEYS = ""
    with pytest.raises(fieldcrypt.FieldCryptoError, match="not configured"):
        fieldcrypt.encrypt("x", "ctx")


# reporting lines, profile edits, skills ------------------------------------------------------------------------


def test_reporting_lines_cannot_loop() -> None:
    a, b, c = (__import__("uuid").uuid4() for _ in range(3))
    check_manager(a, b, {b: c, c: None})
    with pytest.raises(ReportingError, match="manager_is_self"):
        check_manager(a, a, {})
    with pytest.raises(ReportingError, match="reporting_cycle"):
        check_manager(a, b, {b: c, c: a})


def test_profile_edits_check_the_reporting_line_and_the_version(hr: Client, world: World) -> None:
    member, co_owner = world.member_membership_id, world.co_owner_membership_id
    first = hr.get(f"/api/v1/people/{member}").json()
    body = {"manager_id": str(co_owner), "position_id": str(world.position_id)}
    set_manager = send(hr, "PATCH", f"/api/v1/people/{member}", body, first["version"])
    assert set_manager.status_code == 200
    assert set_manager.json()["manager"]["id"] == str(co_owner)
    stale = send(hr, "PATCH", f"/api/v1/people/{member}", {"work_phone": "1"}, first["version"])
    assert stale.status_code == 412
    boss = hr.get(f"/api/v1/people/{co_owner}").json()
    loop = send(hr, "PATCH", f"/api/v1/people/{co_owner}", {"manager_id": str(member)}, boss["version"])
    assert loop.json()["errors"] == [{"field": "manager_id", "code": "reporting_cycle"}]


def test_skills_are_assessed_by_someone_else_and_unassessed_means_unknown(world: World) -> None:
    hr, hr_id = sign_in_as(world, "hr_manager")
    body = {"skills": [{"skill_id": str(world.skill_id), "level": 4}]}
    assessed = send(hr, "PUT", profile_path(world) + "/skills", body)
    assert assessed.status_code == 200, assessed.content
    assert [(s["level"], bool(s["assessed_by"])) for s in assessed.json()["skills"]] == [(4, True)]
    cleared = send(hr, "PUT", profile_path(world) + "/skills", {"skills": []})
    assert cleared.json()["skills"] == []  # no row: unknown, not zero
    own = send(hr, "PUT", f"/api/v1/people/{hr_id}/skills", body)
    assert problem_code(own) == "policy.sod_violation"
    bad = send(
        hr, "PUT", profile_path(world) + "/skills", {"skills": [{"skill_id": str(world.position_id), "level": 2}]}
    )
    assert bad.json()["errors"] == [{"field": "skills", "code": "unknown_skill"}]


# compensation (COMP) ---------------------------------------------------------------------------------------------


def test_compensation_needs_permission_and_class_is_append_only_and_audited(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")  # people.compensation + COMP
    path = profile_path(world) + "/compensation"
    entry = {"amount_minor": 3_000_000, "currency": "EGP", "period": "monthly", "effective_from": "2026-01-01"}
    assert send(owner, "POST", path, entry).status_code == 201
    raise_ = {**entry, "amount_minor": 3_500_000, "effective_from": "2026-07-01", "reason": "Promotion"}
    history = send(owner, "POST", path, raise_).json()
    assert [h["amount_minor"] for h in history] == [3_500_000, 3_000_000]  # earlier entries unchanged
    assert problem_code(send(owner, "POST", path, entry)) == "conflict.duplicate"
    own = send(owner, "POST", f"/api/v1/people/{world.owner_membership_id}/compensation", entry)
    assert problem_code(own) == "policy.sod_violation"
    finance_staff, _ = sign_in_as(world, "finance_staff")  # no people.compensation
    assert finance_staff.get(path).status_code == 403
    profile = owner.get(profile_path(world)).json()
    assert "amount_minor" not in json.dumps(profile)  # pay never rides on the profile
    with tenant_context(world.organization_id):
        events = AuditEvent.objects.filter(action__startswith="people.compensation.")
        assert events.filter(action="people.compensation.viewed").exists()
        assert "3000000" not in json.dumps(list(events.values_list("changes", flat=True)))


# N-21: effective-dated working calendar ----------------------------------------------------------------------------


def test_N_21_a_past_period_is_recalculated_with_the_policy_in_force_then(hr: Client, world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    with tenant_context(world.organization_id), clock.use_clock(clock.FrozenClock(datetime(2026, 5, 10, tzinfo=UTC))):
        calendar.ensure_default()  # Sunday to Thursday, 8 hours
        from contexts.iam.models import Membership
        from contexts.iam.policy import load_actor

        actor = load_actor(Membership.objects.get(id=world.owner_membership_id), mfa_enabled=True)
        calendar.add_work_week(actor, {"valid_from": "2026-06-01", "days": [0, 1, 2, 3, 4], "minutes_per_day": 420})
    with clock.use_clock(clock.FrozenClock(datetime(2026, 8, 1, tzinfo=UTC))):
        may = owner.get(profile_path(world) + "/capacity", {"from": "2026-05-01", "to": "2026-05-31"}).json()
        june = owner.get(profile_path(world) + "/capacity", {"from": "2026-06-01", "to": "2026-06-30"}).json()
    # May 2026 has 21 Sunday-to-Thursday days at 8 h; June 2026 has 22 Monday-to-Friday days at 7 h.
    assert may["minutes"] == 21 * 480
    assert june["minutes"] == 22 * 420


def test_the_calendar_in_force_never_changes(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    weeks = owner.get("/api/v1/calendar/work-weeks").json()
    in_force = next(w for w in weeks if w["in_force_since"])
    removed = send(owner, "DELETE", f"/api/v1/calendar/work-weeks/{in_force['id']}")
    assert problem_code(removed) == "state.invalid_transition"
    today = clock.now().date().isoformat()
    for path, body in (("/api/v1/calendar/work-weeks", {"valid_from": today, "days": [0], "minutes_per_day": 480}),
                       ("/api/v1/calendar/holidays", {"date": today, "name_en": "Today"})):  # fmt: skip
        response = send(owner, "POST", path, body)
        assert response.json()["errors"][0]["code"] == "must_be_future"
    future = send(owner, "DELETE", f"/api/v1/calendar/holidays/{world.holiday_id}")
    assert future.status_code == 204


def test_working_minutes_cut_holidays_and_part_time() -> None:
    week = [WorkWeek(date(2000, 1, 1), frozenset({6, 0, 1, 2, 3}), 480)]
    # 4 to 10 Oct 2026: Sunday to Saturday, with Tuesday 6 Oct (Armed Forces Day) a holiday.
    assert working_minutes(week, {date(2026, 10, 6)}, date(2026, 10, 4), date(2026, 10, 10)) == 4 * 480
    assert working_minutes(week, set(), date(2026, 10, 4), date(2026, 10, 10), capacity_percent=50) == 5 * 240


def test_capacity_respects_employment_dates(hr: Client, world: World) -> None:
    current = hr.get(profile_path(world)).json()
    send(hr, "PATCH", profile_path(world), {"start_date": "2026-05-15", "capacity_percent": 50}, current["version"])
    may = hr.get(profile_path(world) + "/capacity", {"from": "2026-05-01", "to": "2026-05-31"}).json()
    # From Friday 15 May: 17, 18, 19, 20, 21, 24, 25, 26, 27, 28, 31 May = 11 working days at half of 8 h.
    assert may["minutes"] == 11 * 240


# organization structure beyond sales (people.structure) -------------------------------------------------------


def test_structure_authority_follows_the_capability_and_the_function(world: World) -> None:
    hr, _ = sign_in_as(world, "hr_manager")
    design = send(hr, "POST", "/api/v1/org/units", {"kind": "department", "name_en": "Design"})
    assert design.status_code == 201, design.content  # people.structure (A): any department
    director, _ = sign_in_as(world, "sales_director")
    refused = send(director, "POST", "/api/v1/org/units", {"kind": "department", "name_en": "Video"})
    assert refused.json()["errors"] == [{"field": "parent_id", "code": "required"}]
    team = send(director, "POST", "/api/v1/org/units", {"kind": "team", "name_en": "Motion",
                                                        "parent_id": design.json()["id"]})  # fmt: skip
    assert team.status_code == 404  # a design unit is outside the sales structure: not disclosed
    head_identity, head = add_member(world.organization_id, "department_head")
    send(hr, "POST", f"/api/v1/org/units/{design.json()['id']}/leaders", {"membership_id": str(head)})
    head_client = sign_in(Client(), head_identity, head, world.organization_id)
    inside = send(head_client, "POST", "/api/v1/org/units", {"kind": "team", "name_en": "Illustration",
                                                             "parent_id": design.json()["id"]})  # fmt: skip
    assert inside.status_code == 201  # people.structure (D): teams inside the department they lead
    elsewhere = send(head_client, "POST", "/api/v1/org/units", {"kind": "team", "name_en": "Deals",
                                                                "parent_id": str(world.sales_unit_id)})  # fmt: skip
    assert elsewhere.status_code == 404
    member, _ = sign_in_as(world, "team_member")
    assert send(member, "POST", "/api/v1/org/units", {"kind": "department", "name_en": "X"}).status_code == 403


def test_team_leads_read_the_profiles_of_their_team_only(world: World) -> None:
    lead_identity, lead = add_member(world.organization_id, "team_lead")
    hr, _ = sign_in_as(world, "hr_manager")
    send(hr, "POST", f"/api/v1/org/units/{world.team_unit_id}/leaders", {"membership_id": str(lead)})
    client = sign_in(Client(), lead_identity, lead, world.organization_id)
    names = {p["membership_id"] for p in client.get("/api/v1/people").json()}
    assert str(world.member_membership_id) in names  # placed in the team
    assert str(world.owner_membership_id) not in names  # not in the team
    assert client.get(f"/api/v1/people/{world.owner_membership_id}").status_code == 404
    other = build_world("Other tenant")
    assert client.get(f"/api/v1/people/{other.member_membership_id}").status_code == 404
