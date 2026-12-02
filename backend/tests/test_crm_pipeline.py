"""S1.3 CRM: leads, opportunities, the board, activities, custom fields, targets and performance, merge.

Rules: L-1 (leads), L-2, L-3, L-4, L-5, N-22 (lead import). Scopes follow ADR-0029 (owner and owning unit).
"""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from django.test import Client

from contexts.crm.application import opportunities as opportunity_app
from contexts.crm.models import Activity, Company, Contact, Lead, Opportunity
from contexts.iam.models import Membership
from contexts.iam.policy import load_actor
from contexts.org.application import commands as org
from kernel import clock
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, add_member, build_world, problem_code, sign_in, sign_in_as

pytestmark = pytest.mark.django_db


def post(client: Client, path: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    return client.post(path, json.dumps(body), content_type="application/json", headers=headers)


def patch(client: Client, path: str, body: dict[str, Any], version: int) -> Any:
    return client.patch(path, json.dumps(body), content_type="application/json", headers={"If-Match": f'"{version}"'})


@pytest.fixture
def world() -> World:
    return build_world("Pipeline")


@pytest.fixture
def owner(world: World) -> Client:
    client, _ = sign_in_as(world, "owner")
    return client


def stages(client: Client) -> dict[str, str]:
    pipeline = client.get("/api/v1/crm/pipelines").json()[0]
    return {s["name_en"]: s["id"] for s in pipeline["stages"]}


def new_lead(client: Client, **fields: Any) -> Any:
    return post(client, "/api/v1/leads", {"name": f"Lead {uuid.uuid4().hex[:6]}", "currency": "EGP", **fields})


# L-1 -------------------------------------------------------------------------------------------------------------


def test_L_1_lead_with_an_existing_email_in_any_case_or_phone_is_rejected_and_referenced(owner: Client) -> None:
    first = new_lead(owner, email="ahmed@nile.example", phone="+20 100 111 2222").json()
    by_email = new_lead(owner, email="AHMED@Nile.Example")
    assert (by_email.status_code, problem_code(by_email)) == (409, "conflict.duplicate")
    assert by_email.json()["duplicates"] == [{"field": "email", "id": first["id"]}]
    by_phone = new_lead(owner, phone="0020 100 111 2222")
    assert by_phone.json()["duplicates"] == [{"field": "phone", "id": first["id"]}]


# L-2 -------------------------------------------------------------------------------------------------------------


def test_L_2_a_rep_cannot_give_a_lead_or_opportunity_to_someone_outside_their_scope(
    owner: Client, world: World
) -> None:
    rep, _ = sign_in_as(world, "sales_rep")
    lead = new_lead(rep, owner_id=str(world.owner_membership_id))
    assert (lead.status_code, problem_code(lead)) == (403, "policy.forbidden")
    company = post(rep, "/api/v1/companies", {"name": {"en": "Rep client"}}).json()
    deal = post(rep, "/api/v1/opportunities", {"name": "D", "company_id": company["id"], "currency": "EGP",
                                               "owner_id": str(world.owner_membership_id)})  # fmt: skip
    assert problem_code(deal) == "policy.forbidden"
    mine = new_lead(rep).json()
    assert patch(rep, f"/api/v1/leads/{mine['id']}", {"owner_id": str(world.owner_membership_id)}, 1).status_code == 403


# L-3 -------------------------------------------------------------------------------------------------------------


def test_L_3_conversion_reuses_the_company_and_contact_moves_activities_and_converts_once(
    owner: Client, world: World
) -> None:
    with tenant_context(world.organization_id):
        company = Company.objects.get(id=world.company_id)
        contact = Contact.objects.get(id=world.contact_id)
    lead = new_lead(owner, company_name=company.name_en.upper(), contact_name="Salma", email=contact.email).json()
    activity = post(owner, "/api/v1/activities", {"kind": "call", "subject": "Intro", "lead_id": lead["id"]}).json()
    plan = owner.get(f"/api/v1/leads/{lead['id']}/conversion").json()
    assert plan == {"company_id": str(company.id), "company_name": company.name_en, "contact_id": str(contact.id),
                    "creates_company": False, "creates_contact": False}  # fmt: skip
    unconfirmed = post(owner, f"/api/v1/leads/{lead['id']}/convert", {})
    assert (unconfirmed.status_code, problem_code(unconfirmed)) == (409, "state.confirmation_required")
    done = post(owner, f"/api/v1/leads/{lead['id']}/convert", {"confirmed": True})
    assert done.status_code == 201
    opportunity_id = done.json()["opportunity_id"]
    with tenant_context(world.organization_id):
        assert Company.objects.filter(name_en_key=company.name_en_key).count() == 1  # no duplicate company
        opportunity = Opportunity.objects.get(id=opportunity_id)
        assert (opportunity.company_id, opportunity.contact_id, opportunity.lead_id) == (
            company.id, contact.id, uuid.UUID(lead["id"]),
        )  # fmt: skip
        moved = Activity.objects.get(id=activity["id"])
        assert moved.opportunity_id == opportunity.id
        assert Lead.objects.get(id=lead["id"]).status == "converted"
    again = post(owner, f"/api/v1/leads/{lead['id']}/convert", {"confirmed": True})
    assert (again.status_code, problem_code(again)) == (409, "state.invalid_transition")


def test_L_3_conversion_creates_what_is_missing_and_never_links_a_client_the_converter_cannot_see(
    owner: Client, world: World
) -> None:
    fresh = new_lead(owner, company_name="Brand New Co", contact_name="Karim", email="karim@brandnew.example").json()
    post(owner, f"/api/v1/leads/{fresh['id']}/convert", {"confirmed": True})
    with tenant_context(world.organization_id):
        created = Company.objects.get(name_en="Brand New Co")
        assert Contact.objects.get(company=created).email == "karim@brandnew.example"
    rep, _ = sign_in_as(world, "sales_rep")
    hidden = new_lead(rep, company_name="Brand New Co").json()  # the client exists but belongs to the Owner
    refused = post(rep, f"/api/v1/leads/{hidden['id']}/convert", {"confirmed": True})
    assert problem_code(refused) == "conflict.duplicate"
    assert str(created.id) not in refused.content.decode()


# L-4 -------------------------------------------------------------------------------------------------------------


def test_L_4_closing_needs_confirmation_lost_needs_a_reason_and_the_stage_sets_probability_and_close_date(
    owner: Client, world: World
) -> None:
    ids = stages(owner)
    path = f"/api/v1/opportunities/{world.opportunity_id}/move-stage"
    with clock.use_clock(clock.FrozenClock(datetime(2027, 3, 10, 12, tzinfo=UTC))):
        moved = post(owner, path, {"stage_id": ids["Proposal"]}, {"If-Match": '"1"'}).json()
        assert (moved["probability"], moved["actual_close"]) == (50, None)
        unconfirmed = post(owner, path, {"stage_id": ids["Won"]}, {"If-Match": '"2"'})
        assert problem_code(unconfirmed) == "state.confirmation_required"
        no_reason = post(owner, path, {"stage_id": ids["Lost"], "confirmed": True}, {"If-Match": '"2"'})
        assert [e["field"] for e in no_reason.json()["errors"]] == ["lost_reason"]
        lost = post(owner, path, {"stage_id": ids["Lost"], "confirmed": True, "lost_reason": "Budget cut"},
                    {"If-Match": '"2"'}).json()  # fmt: skip
        assert (lost["probability"], lost["actual_close"], lost["lost_reason"]) == (0, "2027-03-10", "Budget cut")
        reopened = post(owner, path, {"stage_id": ids["Negotiation"]}, {"If-Match": '"3"'}).json()
        assert (reopened["actual_close"], reopened["lost_reason"], reopened["probability"]) == (None, "", 75)


# L-5 -------------------------------------------------------------------------------------------------------------


def test_L_5_a_converted_opportunity_keeps_its_client_stage_value_and_currency(owner: Client, world: World) -> None:
    ids = stages(owner)
    post(owner, f"/api/v1/opportunities/{world.opportunity_id}/move-stage", {"stage_id": ids["Won"], "confirmed": True},
         {"If-Match": '"1"'})  # fmt: skip
    with tenant_context(world.organization_id):
        actor = load_actor(Membership.objects.get(id=world.owner_membership_id), mfa_enabled=True)
        opportunity_app.freeze_for_agreement(actor, world.opportunity_id, uuid.uuid4())
    path = f"/api/v1/opportunities/{world.opportunity_id}"
    for change in ({"value_minor": 1}, {"currency": "USD"}):
        refused = patch(owner, path, change, 2)
        assert (refused.status_code, problem_code(refused)) == (409, "state.invalid_transition")
    stage = post(owner, f"{path}/move-stage", {"stage_id": ids["Proposal"]}, {"If-Match": '"2"'})
    assert problem_code(stage) == "state.invalid_transition"
    assert patch(owner, path, {"notes": "Signed in March"}, 2).status_code == 200  # other fields stay editable
    assert owner.get(path).json()["frozen"] is True


# board, activities, custom fields --------------------------------------------------------------------------------


def test_the_board_groups_by_stage_with_totals_per_currency(owner: Client, world: World) -> None:
    post(owner, "/api/v1/opportunities", {"name": "USD deal", "company_id": str(world.company_id), "currency": "USD",
                                          "value_minor": 70_000})  # fmt: skip
    board = owner.get("/api/v1/pipeline/board").json()
    first = board["columns"][0]
    assert first["stage"]["name"]["en"] == "Qualification"
    # The expectation is derived from the opportunities themselves, not from the fixture's size: the column holds
    # exactly the open opportunities in that stage, and its totals are their values summed per currency.
    listed = owner.get("/api/v1/opportunities", {"filter[pipeline_id]": board["pipeline_id"], "limit": 200}).json()
    assert listed["next_cursor"] is None
    in_stage = [o for o in listed["items"] if o["stage"]["id"] == first["stage"]["id"]]
    expected: dict[str, int] = {}
    for o in in_stage:
        expected[o["currency"]] = expected.get(o["currency"], 0) + o["value_minor"]
    assert first["count"] == len(in_stage) >= 3  # the world's deal, its proposal's deal (S1.4), the USD deal
    assert {c["id"] for c in first["cards"]} == {o["id"] for o in in_stage}
    assert first["total_minor"] == expected
    assert first["total_minor"]["USD"] == 70_000  # never summed across currencies
    assert first["total_minor"]["EGP"] == sum(o["value_minor"] for o in in_stage if o["currency"] == "EGP")
    assert [c["stage"]["outcome"] for c in board["columns"]][-2:] == ["won", "lost"]


def test_activities_link_to_records_and_finish_once(owner: Client, world: World) -> None:
    unlinked = post(owner, "/api/v1/activities", {"kind": "task", "subject": "Floating"})
    assert [e["code"] for e in unlinked.json()["errors"]] == ["link_required"]
    rep, _ = sign_in_as(world, "sales_rep")
    hidden = post(rep, "/api/v1/activities", {"kind": "call", "subject": "x", "company_id": str(world.company_id)})
    assert hidden.status_code == 404  # cannot attach work to a record outside one's scope
    done = post(owner, f"/api/v1/activities/{world.activity_id}/finish", {"status": "done", "outcome": "Booked a demo"},
                {"If-Match": '"1"'}).json()  # fmt: skip
    assert (done["status"], done["outcome"]) == ("done", "Booked a demo")
    again = post(owner, f"/api/v1/activities/{world.activity_id}/finish", {"status": "cancelled"}, {"If-Match": '"2"'})
    assert problem_code(again) == "state.invalid_transition"
    listed = owner.get("/api/v1/activities", {"filter[company_id]": str(world.company_id)}).json()["items"]
    assert [a["id"] for a in listed] == [str(world.activity_id)]


def test_custom_fields_are_validated_against_their_definitions(owner: Client) -> None:
    post(owner, "/api/v1/crm/custom-fields", {
        "entity": "companies", "key": "tier", "kind": "select", "label_en": "Tier", "label_ar": "الفئة",
        "required": True,
        "options": [{"value": "gold", "en": "Gold", "ar": "ذهبي"}, {"value": "silver", "en": "Silver", "ar": "فضي"}],
    })  # fmt: skip
    missing = post(owner, "/api/v1/companies", {"name": {"en": "No tier"}})
    assert [(e["field"], e["code"]) for e in missing.json()["errors"]] == [("custom.tier", "required")]
    wrong = post(owner, "/api/v1/companies", {"name": {"en": "Bad tier"}, "custom": {"tier": "platinum", "x": 1}})
    assert {(e["field"], e["code"]) for e in wrong.json()["errors"]} == {
        ("custom.tier", "invalid_choice"),
        ("custom.x", "unknown_field"),
    }
    ok = post(owner, "/api/v1/companies", {"name": {"en": "Gold client"}, "custom": {"tier": "gold"}})
    assert ok.json()["custom"] == {"tier": "gold"}
    field_id = owner.get("/api/v1/crm/custom-fields", {"entity": "companies"}).json()[0]["id"]
    removing = owner.patch(f"/api/v1/crm/custom-fields/{field_id}", json.dumps({"label_en": "Tier", "options": [
        {"value": "gold", "en": "Gold"}]}), content_type="application/json")  # fmt: skip
    assert [e["code"] for e in removing.json()["errors"]] == ["option_removed"]


def test_a_pipeline_needs_open_won_and_lost_stages(owner: Client) -> None:
    bad = post(owner, "/api/v1/crm/pipelines", {"name_en": "Bad", "stages": [{"name_en": "Only", "outcome": "open"}]})
    assert [e["code"] for e in bad.json()["errors"]] == ["needs_open_won_lost"]
    wrong_probability = post(owner, "/api/v1/crm/pipelines", {"name_en": "P", "stages": [
        {"name_en": "A", "outcome": "open", "probability": 10}, {"name_en": "W", "outcome": "won", "probability": 90},
        {"name_en": "L", "outcome": "lost", "probability": 0}]})  # fmt: skip
    assert [e["code"] for e in wrong_probability.json()["errors"]] == ["outcome_mismatch"]


# merge and archive (FR-CRM-01) -----------------------------------------------------------------------------------


def test_merging_moves_everything_to_the_survivor_and_frees_the_duplicate_keys(owner: Client, world: World) -> None:
    duplicate = post(owner, "/api/v1/companies", {"name": {"en": "Nile Foodz"}, "website": "nilefoodz.example"}).json()
    contact = post(owner, "/api/v1/contacts", {"company_id": duplicate["id"], "name": "Hany"}).json()
    merged = post(owner, f"/api/v1/companies/{duplicate['id']}/merge", {"survivor_id": str(world.company_id)})
    assert merged.status_code == 200
    with tenant_context(world.organization_id):
        assert Contact.objects.get(id=contact["id"]).company_id == world.company_id
        loser = Company.objects.get(id=duplicate["id"])
        assert (loser.merged_into_id, loser.archived_at is not None, loser.domain) == (world.company_id, True, "")
        assert AuditEvent.objects.filter(action="crm.company.merged").exists()
    names = [c["name"]["en"] for c in owner.get("/api/v1/companies").json()["items"]]
    assert "Nile Foodz" not in names  # archived companies leave the default list
    again = post(owner, "/api/v1/companies", {"name": {"en": "Other"}, "website": "nilefoodz.example"})
    assert again.status_code == 201  # the merged record gave up its keys


# targets and performance -------------------------------------------------------------------------------------------


def test_performance_credits_the_team_at_closing_even_after_the_owner_moves(world: World) -> None:
    org_id = world.organization_id
    manager_identity, manager_id = add_member(org_id, "sales_manager")
    rep_identity, rep_id = add_member(org_id, "sales_rep")
    with tenant_context(org_id):
        owner_actor = load_actor(Membership.objects.get(id=world.owner_membership_id), mfa_enabled=True)
        group = org.create_unit(
            owner_actor, kind="group", name_en="Group", name_ar="", parent_id=world.sales_unit_id
        ).id
        team_a = org.create_unit(owner_actor, kind="team", name_en="Team A", name_ar="", parent_id=group).id
        team_b = org.create_unit(owner_actor, kind="team", name_en="Team B", name_ar="", parent_id=group).id
        org.appoint_leader(owner_actor, group, manager_id)
        org.place_member(owner_actor, team_a, rep_id, "follow")
    manager = sign_in(Client(), manager_identity, manager_id, org_id)
    rep = sign_in(Client(), rep_identity, rep_id, org_id)
    company = post(rep, "/api/v1/companies", {"name": {"en": "Rep account"}}).json()
    ids = stages(rep)
    with clock.use_clock(clock.FrozenClock(datetime(2027, 3, 5, tzinfo=UTC))):
        deal = post(rep, "/api/v1/opportunities", {"name": "March deal", "company_id": company["id"], "currency": "EGP",
                                                   "value_minor": 2_000_000}).json()  # fmt: skip
        post(rep, f"/api/v1/opportunities/{deal['id']}/move-stage", {"stage_id": ids["Won"], "confirmed": True},
             {"If-Match": '"1"'})  # fmt: skip
    target = manager.put("/api/v1/sales/targets", json.dumps({"month": "2027-03", "unit_id": str(team_a),
                                                              "amount_minor": 5_000_000, "currency": "EGP"}),
                         content_type="application/json")  # fmt: skip
    assert target.status_code == 204
    own = manager.put("/api/v1/sales/targets", json.dumps({"month": "2027-03", "unit_id": str(group),
                                                           "amount_minor": 1, "currency": "EGP"}),
                      content_type="application/json")  # fmt: skip
    assert problem_code(own) == "policy.forbidden"  # never one's own target
    with tenant_context(org_id):
        org.place_member(owner_actor, team_b, rep_id, "follow")  # the rep moves; the deal follows them
    rows = {r["subject"]["name_en"]: r for r in manager.get("/api/v1/sales/reports/performance",
                                                            {"month": "2027-03"}).json() if r["subject"]}  # fmt: skip
    assert rows["Team A"]["won_minor"] == {"EGP": 2_000_000}  # credited where it was won
    assert rows["Team A"]["target_minor"] == {"EGP": 5_000_000}
    assert "won_minor" not in rows.get("Team B", {}) or rows["Team B"]["won_minor"] == {}
    rep_view = rep.get("/api/v1/sales/reports/performance", {"month": "2027-03", "by": "member"}).json()
    assert [r["won_count"] for r in rep_view] == [1]


# lead import and export (N-22, FR-CRM-05) --------------------------------------------------------------------------


def test_N_22_lead_import_is_all_or_nothing_with_row_errors(owner: Client, world: World) -> None:
    text = "Lead,Email,Expected value,Currency,Source\nA,a@x.example,15000.50,EGP,Referral\nB,a@x.example,1,EGP,Nope\n"
    report = post(owner, "/api/v1/leads/import", {"csv": text}).json()
    assert report["errors"] == [
        {"row": 3, "field": "email", "code": "duplicate_in_file"},
        {"row": 3, "field": "source", "code": "unknown_source"},
    ]
    fixed = text.replace("B,a@x.example,1,EGP,Nope", "B,b@x.example,1,EGP,ترشيح")
    done = post(owner, "/api/v1/leads/import", {"csv": fixed, "mode": "commit"}, {"Idempotency-Key": str(uuid.uuid4())})
    assert done.json()["created"] == 2
    with tenant_context(world.organization_id):
        assert Lead.objects.get(email="a@x.example").value_minor == 1_500_050
    exported = owner.get("/api/v1/leads/export").content.decode()
    assert "15000.50" in exported
    assert "Referral" in exported


def test_team_scopes_apply_to_leads_and_opportunities(world: World) -> None:
    rep, _ = sign_in_as(world, "sales_rep")
    mine = new_lead(rep).json()
    assert [lead["id"] for lead in rep.get("/api/v1/leads").json()["items"]] == [mine["id"]]
    assert rep.get(f"/api/v1/leads/{world.lead_id}").status_code == 404
    assert rep.get(f"/api/v1/opportunities/{world.opportunity_id}").status_code == 404
    assert rep.get("/api/v1/pipeline/board").json()["columns"][0]["count"] == 0
    assert problem_code(rep.get("/api/v1/leads/export")) == "policy.forbidden"
