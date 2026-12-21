"""S1.2: the approvals engine and leave. Rules A-7, A-8, N-12, N-13, N-14 and SOD-1 (with its database backstop);
the inbox, chains from versioned policy, version binding, commercial approvals on the engine, leave defaults,
sensitive (sick) reasons and holidays per legal entity."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.test import Client

from contexts.approvals.models import ApprovalStep
from contexts.people.domain.leave import counted_days
from contexts.people.models import LeaveLedgerEntry
from kernel import clock
from kernel.tenancy import tenant_context
from tests.support import World, add_member, build_world, next_working_days, problem_code, sign_in, sign_in_as

pytestmark = pytest.mark.django_db


def send(client: Client, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.generic(method, path, json.dumps(body) if body is not None else "", content_type="application/json")


@pytest.fixture
def world() -> World:
    return build_world("Leave")


def member_client(world: World) -> Client:
    return sign_in(Client(), world.member, world.member_membership_id, world.organization_id)


def lead_client(world: World) -> Client:
    """The co-owner leads the member's team: the first step of the default leave chain."""
    from contexts.iam.models import Identity, Membership

    with tenant_context(world.organization_id):
        identity = Identity.objects.get(id=Membership.objects.get(id=world.co_owner_membership_id).identity_id)
    return sign_in(Client(), identity, world.co_owner_membership_id, world.organization_id)


def annual(world: World) -> str:
    return str(world.leave_type_id)


def ask(client: Client, world: World, start: date, end: date, units: str, **extra: Any) -> Any:
    body = {"leave_type_id": annual(world), "start_date": start.isoformat(), "end_date": end.isoformat(),
            "units": units, **extra}  # fmt: skip
    return send(client, "POST", "/api/v1/leave/requests", body)


def approval_of(client: Client, request_id: str) -> dict[str, Any]:
    return dict(client.get(f"/api/v1/leave/requests/{request_id}").json())


def balance(client: Client, year: int) -> dict[str, Any]:
    rows = client.get("/api/v1/leave/balances", {"year": year}).json()
    return dict(next(r for r in rows if r["code"] == "annual"))


# A-7 -------------------------------------------------------------------------------------------------------------


def test_A_7_overlap_and_wrong_units_are_rejected_and_the_chain_comes_from_policy(world: World) -> None:
    member = member_client(world)
    _start, end = next_working_days(2)  # the World's pending request already covers these days
    overlap = ask(member, world, end, end, "1")
    assert overlap.json()["errors"][0]["code"] == "overlaps_existing_leave"
    later_start, later_end = next_working_days(3, after_days=21)
    wrong = ask(member, world, later_start, later_end, "2")  # 3 working days counted
    assert wrong.json()["errors"] == [{"field": "units", "code": "units_mismatch"}]
    long_start, _long_end = next_working_days(7, after_days=35)  # Sun..Sat = 5 working days
    created = ask(member, world, long_start, long_start + timedelta(days=7), "6")
    assert created.status_code == 201, created.content  # 6 working days: over five, so HR joins the chain
    approval = member.get(f"/api/v1/approvals/{created.json()['approval_id']}").json()
    # Over five days, HR joins the chain; a waiting step shows its rule and resolves people when it becomes active.
    assert [s["rule"] for s in approval["steps"]] == ["team_lead", "role:hr_manager"]
    assert [s["status"] for s in approval["steps"]] == ["pending", "waiting"]


# A-8, N-12 -------------------------------------------------------------------------------------------------------


def test_A_8_two_stage_chain_deducts_only_at_the_final_approval_and_never_by_oneself(world: World) -> None:
    hr_identity, hr = add_member(world.organization_id, "hr_manager")
    hr_client = sign_in(Client(), hr_identity, hr, world.organization_id)
    member = member_client(world)
    start, _ = next_working_days(1, after_days=42)
    created = ask(member, world, start, start + timedelta(days=7), "6")
    request_id, approval_id = created.json()["id"], created.json()["approval_id"]
    year = start.year
    before = balance(member, year)
    own = send(member, "POST", f"/api/v1/approvals/{approval_id}/decide", {"decision": "approve"})
    assert (own.status_code, problem_code(own)) == (403, "policy.sod_violation")  # SOD-1
    early = send(hr_client, "POST", f"/api/v1/approvals/{approval_id}/decide", {"decision": "approve"})
    assert early.status_code == 404  # not a participant yet: nothing is disclosed
    lead = lead_client(world)
    first = send(lead, "POST", f"/api/v1/approvals/{approval_id}/decide", {"decision": "approve"})
    assert first.status_code == 200, first.content
    assert [s["status"] for s in first.json()["steps"]] == ["approved", "pending"]
    middle = balance(member, year)
    assert Decimal(str(middle["used"])) == Decimal(str(before["used"]))  # nothing deducted after stage one
    assert approval_of(member, request_id)["status"] == "pending"
    assert hr_client.get("/api/v1/approvals/inbox").json()[0]["id"] == approval_id
    final = send(hr_client, "POST", f"/api/v1/approvals/{approval_id}/decide", {"decision": "approve"})
    assert final.json()["status"] == "approved"
    after = balance(member, year)
    assert Decimal(str(after["used"])) - Decimal(str(before["used"])) == Decimal(6)
    assert approval_of(member, request_id)["status"] == "approved"


def test_N_12_approved_leave_reduces_capacity_and_nothing_else(world: World) -> None:
    member = member_client(world)
    start, end = next_working_days(2, after_days=63)
    created = ask(member, world, start, end, "2").json()
    path = f"/api/v1/people/{world.member_membership_id}/capacity"
    window = {"from": start.isoformat(), "to": (start + timedelta(days=6)).isoformat()}
    owner, _ = sign_in_as(world, "owner")
    before = owner.get(path, window).json()
    send(lead_client(world), "POST", f"/api/v1/approvals/{created['approval_id']}/decide", {"decision": "approve"})
    after = owner.get(path, window).json()
    assert before["minutes"] - after["minutes"] == 2 * 480  # 16 h
    assert after["leave_minutes"] == 2 * 480
    profile = owner.get(f"/api/v1/people/{world.member_membership_id}").json()
    assert "leave" not in json.dumps(profile["skills"])  # no performance or skill signal changes


# N-13 ------------------------------------------------------------------------------------------------------------


def test_N_13_cancelling_approved_leave_reverses_the_ledger_and_restores_capacity(world: World) -> None:
    member = member_client(world)
    start, end = next_working_days(2, after_days=84)
    created = ask(member, world, start, end, "2").json()
    send(lead_client(world), "POST", f"/api/v1/approvals/{created['approval_id']}/decide", {"decision": "approve"})
    used = Decimal(str(balance(member, start.year)["used"]))
    hr, _ = sign_in_as(world, "hr_manager")
    no_reason = send(hr, "POST", f"/api/v1/leave/requests/{created['id']}/cancel", {})
    assert problem_code(no_reason) == "validation.invalid"
    cancelled = send(hr, "POST", f"/api/v1/leave/requests/{created['id']}/cancel", {"reason": "Project moved"})
    assert cancelled.json()["status"] == "cancelled"
    assert Decimal(str(balance(member, start.year)["used"])) == used - 2
    with tenant_context(world.organization_id):
        kinds = list(LeaveLedgerEntry.objects.filter(request_id=created["id"]).values_list("kind", "units"))
    assert sorted(k for k, _ in kinds) == ["reversal", "usage"]
    assert sum(u for _, u in kinds) == 0  # the reversal cancels the usage exactly
    owner, _ = sign_in_as(world, "owner")
    capacity = owner.get(f"/api/v1/people/{world.member_membership_id}/capacity",
                         {"from": start.isoformat(), "to": end.isoformat()}).json()  # fmt: skip
    assert capacity["leave_minutes"] == 0


# N-14 ------------------------------------------------------------------------------------------------------------


def test_N_14_cross_year_leave_posts_usage_to_each_year() -> None:
    def sunday_to_thursday(day: date) -> bool:
        return day.weekday() in (6, 0, 1, 2, 3)

    # Tuesday 29 Dec 2026 to Monday 4 Jan 2027: Tue, Wed, Thu in 2026; Sun, Mon in 2027.
    split = counted_days(date(2026, 12, 29), date(2027, 1, 4), is_working_day=sunday_to_thursday)
    assert split == {2026: Decimal(3), 2027: Decimal(2)}
    half = counted_days(date(2026, 12, 31), date(2027, 1, 3), is_working_day=sunday_to_thursday, start_half=True)
    assert half == {2026: Decimal("0.5"), 2027: Decimal(1)}


def test_N_14_the_ledger_holds_one_usage_entry_per_year(world: World) -> None:
    with clock.use_clock(clock.FrozenClock(datetime(2026, 11, 1, tzinfo=UTC))):
        member = member_client(world)
        created = ask(member, world, date(2026, 12, 29), date(2027, 1, 4), "5").json()
        send(lead_client(world), "POST", f"/api/v1/approvals/{created['approval_id']}/decide", {"decision": "approve"})
    with tenant_context(world.organization_id):
        usage = dict(
            LeaveLedgerEntry.objects.filter(request_id=created["id"], kind="usage").values_list("year", "units")
        )
    assert usage == {2026: Decimal(-3), 2027: Decimal(-2)}


# SOD-1: the database backstop -----------------------------------------------------------------------------------


def test_SOD_1_the_database_refuses_a_self_decided_step(world: World) -> None:
    with tenant_context(world.organization_id):
        step = ApprovalStep.objects.get(request_id=world.leave_approval_id, position=0)
        step.decided_by_id = step.requester_id
        with pytest.raises(IntegrityError), transaction.atomic():
            step.save()


# inbox, visibility, versions, chains ---------------------------------------------------------------------------


def test_the_inbox_shows_only_what_waits_for_me_and_requests_are_for_participants_only(world: World) -> None:
    lead = lead_client(world)
    inbox = lead.get("/api/v1/approvals/inbox").json()
    assert [r["id"] for r in inbox] == [str(world.leave_approval_id)]
    assert inbox[0]["can_decide"] is True
    member = member_client(world)
    assert member.get("/api/v1/approvals/inbox").json() == []
    assert [r["id"] for r in member.get("/api/v1/approvals/mine").json()] == [str(world.leave_approval_id)]
    outsider, _ = sign_in_as(world, "sales_rep")
    assert outsider.get(f"/api/v1/approvals/{world.leave_approval_id}").status_code == 404
    reject = send(lead, "POST", f"/api/v1/approvals/{world.leave_approval_id}/decide", {"decision": "reject"})
    assert reject.json()["errors"] == [{"field": "comment", "code": "comment_required"}]


def test_a_decision_is_bound_to_the_submitted_version(world: World) -> None:
    from contexts.people.models import LeaveRequest

    with tenant_context(world.organization_id):
        LeaveRequest.objects.filter(id=world.leave_request_id).update(version=2)  # changed after submission
    stale = send(lead_client(world), "POST", f"/api/v1/approvals/{world.leave_approval_id}/decide",
                 {"decision": "approve"})  # fmt: skip
    assert (stale.status_code, problem_code(stale)) == (412, "conflict.version_mismatch")


def test_chains_change_only_from_a_future_moment(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    past = send(
        owner,
        "POST",
        "/api/v1/approvals/chains",
        {"request_type": "leave", "valid_from": "2020-01-01T00:00:00Z", "steps": [{"rules": ["manager"]}]},
    )
    assert past.json()["errors"] == [{"field": "valid_from", "code": "must_be_future"}]
    bad = send(
        owner,
        "POST",
        "/api/v1/approvals/chains",
        {"request_type": "leave", "valid_from": "2099-01-01T00:00:00Z", "steps": [{"rules": ["boss"]}]},
    )
    assert bad.json()["errors"] == [{"field": "steps", "code": "invalid_rule"}]
    chains = owner.get("/api/v1/approvals/chains").json()
    assert {c["request_type"] for c in chains} >= {"leave", "proposal_discount", "agreement", "change_order"}


# commercial approvals on the engine ----------------------------------------------------------------------------


def test_a_proposal_discount_waits_in_the_inbox_of_another_approver(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    reviewer_identity, reviewer = add_member(world.organization_id, "owner")
    reviewer_client = sign_in(Client(), reviewer_identity, reviewer, world.organization_id)
    p = owner.get(f"/api/v1/proposals/{world.proposal_id}").json()
    lines = {"lines": [{"service_id": str(world.service_id), "quantity": "10", "discount_bp": 1000}]}
    p = owner.generic("PUT", f"/api/v1/proposals/{p['id']}/lines", json.dumps(lines), content_type="application/json",
                      headers={"If-Match": f'"{p["lock"]}"'}).json()  # fmt: skip
    owner.generic("POST", f"/api/v1/proposals/{p['id']}/submit", "", headers={"If-Match": f'"{p["lock"]}"'})
    waiting = [
        r for r in reviewer_client.get("/api/v1/approvals/inbox").json() if r["request_type"] == "proposal_discount"
    ]
    assert len(waiting) == 1
    own_inbox = owner.get("/api/v1/approvals/inbox").json()
    assert all(r["request_type"] != "proposal_discount" for r in own_inbox)  # the submitter never sees their own
    decided = send(reviewer_client, "POST", f"/api/v1/approvals/{waiting[0]['id']}/decide",
                   {"decision": "approve", "comment": "Strategic"})  # fmt: skip
    assert decided.json()["status"] == "approved"
    assert owner.get(f"/api/v1/proposals/{world.proposal_id}").json()["status"] == "approved"


# leave types, sick leave, holidays per entity -------------------------------------------------------------------


def test_defaults_follow_the_labour_law_and_sick_leave_has_no_assumed_entitlement(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    types = {t["code"]: t for t in owner.get("/api/v1/leave/types").json()}
    assert set(types) >= {"annual", "casual", "sick", "maternity", "paternity", "unpaid"}
    assert [t["days"] for t in types["annual"]["policies"][0]["tiers"]] == [15, 21, 30, 30]
    assert types["casual"]["deducts_from"] == "annual"
    assert Decimal(str(types["casual"]["max_per_request"])) == 2
    assert types["sick"]["needs_balance"] is False
    assert types["sick"]["policies"] == []
    assert types["annual"]["legal_note"] == "review_legal"
    assert types["sick"]["legal_note"] == "no_default_entitlement"


def test_casual_leave_draws_on_annual_with_its_own_caps(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    casual = next(t for t in owner.get("/api/v1/leave/types").json() if t["code"] == "casual")["id"]
    member = member_client(world)
    start, _ = next_working_days(3, after_days=105)
    too_long = send(member, "POST", "/api/v1/leave/requests", {"leave_type_id": casual, "start_date": start.isoformat(),
                    "end_date": (start + timedelta(days=2)).isoformat(), "units": "3"})  # fmt: skip
    assert {e["code"] for e in too_long.json()["errors"]} == {"over_max_per_request"}
    ok = send(member, "POST", "/api/v1/leave/requests", {"leave_type_id": casual, "start_date": start.isoformat(),
              "end_date": start.isoformat(), "units": "1"})  # fmt: skip
    assert ok.status_code == 201
    assert Decimal(str(balance(member, start.year)["pending"])) >= 1  # counted against annual leave


def test_sick_leave_reasons_are_health_data(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    sick = next(t for t in owner.get("/api/v1/leave/types").json() if t["code"] == "sick")["id"]
    member = member_client(world)
    start, _ = next_working_days(1, after_days=126)
    created = send(member, "POST", "/api/v1/leave/requests", {"leave_type_id": sick, "start_date": start.isoformat(),
                   "end_date": start.isoformat(), "units": "1", "reason": "Migraine"})  # fmt: skip
    assert created.json()["reason"] == "Migraine"  # one's own
    lead_view = lead_client(world).get(f"/api/v1/leave/requests/{created.json()['id']}").json()
    assert lead_view["reason"] is None  # the approver sees it is sick leave, not why
    hr, _ = sign_in_as(world, "hr_manager")
    assert hr.get(f"/api/v1/leave/requests/{created.json()['id']}").json()["reason"] == "Migraine"  # HLTH


def test_holidays_of_a_legal_entity_apply_to_its_people_only(world: World) -> None:
    owner, _ = sign_in_as(world, "owner")
    entity = send(
        owner,
        "POST",
        "/api/v1/finance/legal-entities",
        {"name_en": "Gulf office", "country": "AE", "base_currency": "AED", "prefix": "GU"},
    ).json()
    day, _ = next_working_days(1, after_days=140)
    send(owner, "POST", "/api/v1/calendar/holidays", {"date": day.isoformat(), "name_en": "UAE day",
                                                      "legal_entity_id": entity["id"]})  # fmt: skip
    hr, _ = sign_in_as(world, "hr_manager")
    path = f"/api/v1/people/{world.member_membership_id}"
    window = {"from": day.isoformat(), "to": day.isoformat()}
    assert owner.get(path + "/capacity", window).json()["minutes"] == 480  # Egyptian entity: a working day
    version = hr.get(path).json()["version"]
    hr.generic("PATCH", path, json.dumps({"legal_entity_id": entity["id"]}), content_type="application/json",
               headers={"If-Match": f'"{version}"'})  # fmt: skip
    assert owner.get(path + "/capacity", window).json()["minutes"] == 0  # the Gulf entity's holiday


def test_a_change_to_a_closed_year_corrects_the_carryover_of_the_years_after(world: World) -> None:
    from contexts.people.models import LeavePolicy

    with tenant_context(world.organization_id):
        LeavePolicy.objects.filter(leave_type_id=world.leave_type_id).update(carryover_cap=Decimal(10))
    hr, member = lead_client(world), member_client(world)
    path = f"/api/v1/leave/adjustments/{world.member_membership_id}"

    def adjust(year: int, units: Decimal, note: str) -> None:
        body = {"leave_type_id": annual(world), "year": year, "units": str(units), "note": note}
        assert send(hr, "POST", path, body).status_code == 201

    def left(year: int) -> Decimal:  # what the year holds; pending requests are not carried, nor counted here
        row = balance(member, year)
        return Decimal(row["granted"]) - Decimal(row["used"])

    adjust(2026, 4 - left(2026), "Four days left in 2026")
    assert left(2027) > 4  # opening 2027 carries the four days
    adjust(2027, 4 - left(2027), "Only the carried days left in 2027")
    assert left(2028) > 4  # opening 2028 carries those four days on
    grant_2028 = left(2028) - 4

    adjust(2026, Decimal(8), "Overtime compensation")  # 2026 corrected after 2027 and 2028 opened: 12 days
    assert left(2027) == 10  # the cap
    assert left(2028) == grant_2028 + 10  # 2027 now leaves ten, and that carries on in turn
    with tenant_context(world.organization_id):
        fixes = LeaveLedgerEntry.objects.filter(membership_id=world.member_membership_id, kind="carry_fix")
        assert sorted((f.year, f.units) for f in fixes) == [(2027, 6), (2028, 6)]  # new entries, never edits

    adjust(2026, Decimal(-12), "Recorded twice")
    assert (left(2027), left(2028)) == (0, grant_2028)  # nothing left to carry, all the way down
    assert (left(2027), left(2028)) == (0, grant_2028)  # and reading again posts nothing more


def test_balance_adjustments_are_for_organization_wide_approvers_only(world: World) -> None:
    body = {"leave_type_id": annual(world), "year": 2026, "units": "2", "note": "Overtime compensation"}
    lead = lead_client(world)  # an Owner, so also an organization-wide approver
    team_lead_identity, team_lead = add_member(world.organization_id, "team_lead")
    narrow = sign_in(Client(), team_lead_identity, team_lead, world.organization_id)
    path = f"/api/v1/leave/adjustments/{world.member_membership_id}"
    assert send(narrow, "POST", path, body).status_code == 404  # approves for a team at most: not here
    assert send(lead, "POST", path, body).status_code == 201
    member = member_client(world)
    own = send(lead, "POST", f"/api/v1/leave/adjustments/{world.co_owner_membership_id}", body)
    assert problem_code(own) == "policy.sod_violation"
    assert member.get(f"/api/v1/approvals/{uuid.uuid4()}").status_code == 404
