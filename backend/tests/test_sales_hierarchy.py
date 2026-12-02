"""Four-level sales organization (ADR-0029): Sales Director -> Sales Managers -> Team Leaders -> Representatives.

The organization under test:

    Sales (department, function sales)          Director (DIR)
    ├─ Group 1                                  Manager M1
    │  ├─ Team 1                                Team leader TL1; reps R1, TL1
    │  └─ Team 2                                rep R2
    └─ Group 2                                  Manager M2
       └─ Team 3                                Team leader TL3; rep R3, TL3
    Delivery (department, not sales)
       └─ Studio                                N (a team member, not in sales)

Clients: one owned by each of R1, R2, R3, TL1; one owned by N (outside sales); one owned by the Owner (no unit).
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from django.test import Client

from contexts.crm.application import companies
from contexts.iam.catalogue import PRIVILEGED_ROLES
from contexts.iam.models import Membership
from contexts.iam.policy import load_actor
from contexts.org.application import commands as org
from contexts.org.models import UnitMembership
from kernel import clock
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, add_member, build_world, problem_code, sign_in

pytestmark = pytest.mark.django_db


@dataclass
class SalesOrg:
    world: World
    units: dict[str, uuid.UUID]
    people: dict[str, tuple[Any, uuid.UUID]]  # name -> (identity, membership id)
    clients: dict[str, uuid.UUID]  # name -> company id

    def client(self, who: str) -> Client:
        identity, membership_id = self.people[who]
        return sign_in(Client(), identity, membership_id, self.world.organization_id)

    def mid(self, who: str) -> uuid.UUID:
        return self.people[who][1]

    def owner_actor(self) -> Any:
        with tenant_context(self.world.organization_id):
            membership = Membership.objects.get(id=self.world.owner_membership_id)
            return load_actor(membership, mfa_enabled=True)


ROLES = {
    "DIR": "sales_director",
    "M1": "sales_manager",
    "M2": "sales_manager",
    "TL1": "sales_team_lead",
    "TL3": "sales_team_lead",
    "R1": "sales_rep",
    "R2": "sales_rep",
    "R3": "sales_rep",
    "N": "team_member",
}


@pytest.fixture
def sales() -> SalesOrg:
    world = build_world("Sales org")
    org_id = world.organization_id
    people = {name: add_member(org_id, role) for name, role in ROLES.items()}
    with tenant_context(org_id):
        owner = load_actor(Membership.objects.get(id=world.owner_membership_id), mfa_enabled=True)

        def unit(kind: str, name: str, parent: uuid.UUID | None, function: str = "") -> uuid.UUID:
            return org.create_unit(owner, kind=kind, name_en=name, name_ar="", parent_id=parent, function=function).id

        units: dict[str, uuid.UUID] = {"S": unit("department", "Sales HQ", None, "sales")}
        units["G1"] = unit("group", "Group 1", units["S"])
        units["G2"] = unit("group", "Group 2", units["S"])
        units["T1"] = unit("team", "Team 1", units["G1"])
        units["T2"] = unit("team", "Team 2", units["G1"])
        units["T3"] = unit("team", "Team 3", units["G2"])
        units["X"] = unit("department", "Delivery", None)
        units["XT"] = unit("team", "Studio", units["X"])
        for who, where in {
            "DIR": "S", "M1": "G1", "M2": "G2", "TL1": "T1", "R1": "T1", "R2": "T2", "TL3": "T3", "R3": "T3", "N": "XT",
        }.items():  # fmt: skip
            org.place_member(owner, units[where], people[who][1], "follow")
        for who, where in {"DIR": "S", "M1": "G1", "M2": "G2", "TL1": "T1", "TL3": "T3"}.items():
            org.appoint_leader(owner, units[where], people[who][1])
        clients = {}
        for who in ("R1", "R2", "R3", "TL1", "N"):
            clients[who] = companies.create_company(owner, {"name_en": f"Client of {who}"}, owner_id=people[who][1]).id
        clients["OWNER"] = companies.create_company(owner, {"name_en": "Client of OWNER"}).id
    return SalesOrg(world, units, people, clients)


def visible(client: Client) -> set[str]:
    items = client.get("/api/v1/companies", {"limit": 200}).json()["items"]
    return {c["name"]["en"].removeprefix("Client of ") for c in items if c["name"]["en"].startswith("Client of ")}


def post(client: Client, path: str, body: dict[str, Any]) -> Any:
    return client.post(path, json.dumps(body), content_type="application/json")


# 1. which records ------------------------------------------------------------------------------------------------

EXPECTED = {
    "DIR": {"R1", "R2", "R3", "TL1", "N", "OWNER"},  # the whole Sales Department, plus unassigned records
    "M1": {"R1", "R2", "TL1"},  # both teams of Group 1
    "M2": {"R3"},
    "TL1": {"R1", "TL1"},  # Team 1 only
    "TL3": {"R3"},
    "R1": {"R1"},  # own records only
    "R2": {"R2"},
    "R3": {"R3"},
    "N": set(),  # not in sales; no CRM capability
}


@pytest.mark.parametrize("who", list(EXPECTED))
def test_each_level_sees_exactly_its_part_of_the_organization(sales: SalesOrg, who: str) -> None:
    client = sales.client(who)
    if who == "N":
        assert problem_code(client.get("/api/v1/companies")) == "policy.forbidden"
        return
    assert visible(client) == EXPECTED[who]


@pytest.mark.parametrize(
    ("who", "target"), [("TL1", "R2"), ("M1", "R3"), ("R1", "R2"), ("TL3", "TL1"), ("M2", "OWNER")]
)
def test_records_outside_the_hierarchy_are_not_found_by_id(sales: SalesOrg, who: str, target: str) -> None:
    client = sales.client(who)
    company_id = sales.clients[target]
    assert client.get(f"/api/v1/companies/{company_id}").status_code == 404
    patch = client.patch(
        f"/api/v1/companies/{company_id}", json.dumps({"industry": "x"}), content_type="application/json",
        headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert patch.status_code == 404


def test_filters_and_search_cannot_widen_the_scope(sales: SalesOrg) -> None:
    m1 = sales.client("M1")
    assert m1.get("/api/v1/companies", {"filter[team_id]": str(sales.units["T3"])}).json()["items"] == []
    assert m1.get("/api/v1/companies", {"q": "Client of R3"}).json()["items"] == []
    assert m1.get("/api/v1/companies", {"filter[owner_id]": str(sales.mid("R3"))}).json()["items"] == []
    names = {
        c["name"]["en"]
        for c in m1.get("/api/v1/companies", {"filter[team_id]": str(sales.units["T1"])}).json()["items"]
    }
    assert names == {"Client of R1", "Client of TL1"}


def test_the_director_sees_nothing_outside_sales(sales: SalesOrg) -> None:
    director = sales.client("DIR")
    assert problem_code(director.get("/api/v1/memberships")) == "policy.forbidden"
    assert problem_code(director.get("/api/v1/privileged-grants")) == "policy.forbidden"


def test_contacts_follow_their_client(sales: SalesOrg) -> None:
    owner = sales.client("DIR")
    for who in ("R1", "R2"):
        post(owner, "/api/v1/contacts", {"company_id": str(sales.clients[who]), "name": f"Contact of {who}"})
    names = {c["name"] for c in sales.client("TL1").get("/api/v1/contacts").json()["items"]}
    assert "Contact of R1" in names
    assert "Contact of R2" not in names


# 2. what they can do ---------------------------------------------------------------------------------------------


def test_representatives_cannot_reassign_or_export(sales: SalesOrg) -> None:
    rep = sales.client("R1")
    moved = rep.patch(
        f"/api/v1/companies/{sales.clients['R1']}", json.dumps({"owner_id": str(sales.mid("R2"))}),
        content_type="application/json", headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert (moved.status_code, problem_code(moved)) == (403, "policy.forbidden")
    assert problem_code(rep.get("/api/v1/companies/export")) == "policy.forbidden"
    assert problem_code(rep.get("/api/v1/crm/assignees")) == "policy.forbidden"


def test_a_team_leader_reassigns_only_inside_the_team(sales: SalesOrg) -> None:
    tl1 = sales.client("TL1")
    names = {p["id"] for p in tl1.get("/api/v1/crm/assignees").json()}
    assert names == {str(sales.mid("TL1")), str(sales.mid("R1"))}
    outside = post(
        tl1, "/api/v1/companies/reassign", {"company_ids": [str(sales.clients["R1"])], "owner_id": str(sales.mid("R2"))}
    )
    assert problem_code(outside) == "policy.forbidden"
    unreachable = post(
        tl1, "/api/v1/companies/reassign", {"company_ids": [str(sales.clients["R2"])], "owner_id": str(sales.mid("R1"))}
    )
    assert unreachable.status_code == 404  # all-or-nothing: no record of another team is touched or disclosed


def test_a_manager_moves_records_between_their_teams_and_the_stamp_follows(sales: SalesOrg) -> None:
    m1 = sales.client("M1")
    done = post(
        m1, "/api/v1/companies/reassign", {"company_ids": [str(sales.clients["R1"])], "owner_id": str(sales.mid("R2"))}
    )
    assert done.json() == {"reassigned": 1}
    record = m1.get(f"/api/v1/companies/{sales.clients['R1']}").json()
    assert record["team"]["id"] == str(sales.units["T2"])
    assert "R1" not in visible(sales.client("TL1"))  # it left Team 1
    assert visible(sales.client("R2")) == {"R1", "R2"}
    with tenant_context(sales.world.organization_id):
        assert AuditEvent.objects.filter(action="crm.company.reassigned", target_id=str(sales.clients["R1"])).exists()


def test_exports_cover_exactly_the_exporters_scope(sales: SalesOrg) -> None:
    text = sales.client("TL1").get("/api/v1/companies/export").content.decode()
    assert "Client of R1" in text
    assert "Client of TL1" in text
    assert "Client of R2" not in text
    director = sales.client("DIR").get("/api/v1/companies/export").content.decode()
    assert all(f"Client of {who}" in director for who in ("R1", "R2", "R3", "OWNER"))


def test_imports_cannot_assign_records_outside_the_importers_reach(sales: SalesOrg) -> None:
    _, r3 = sales.people["R3"]
    r3_email = sales.people["R3"][0].email
    r2_email = sales.people["R2"][0].email
    tl1 = post(sales.client("TL1"), "/api/v1/companies/import", {"csv": f"name_en,owner_email\nX1,{r3_email}\n"})
    assert tl1.json()["errors"] == [{"row": 2, "field": "owner_email", "code": "out_of_scope"}]
    rep = post(sales.client("R1"), "/api/v1/companies/import", {"csv": f"name_en,owner_email\nX2,{r2_email}\n"})
    assert rep.json()["errors"] == [{"row": 2, "field": "owner_email", "code": "not_allowed"}]
    assert r3


def test_reports_aggregate_only_what_the_reader_may_see(sales: SalesOrg) -> None:
    rows = sales.client("M1").get("/api/v1/sales/reports/clients").json()
    teams = {r["team"]["name"]["en"]: r["total"] for r in rows if r["team"]}
    assert teams == {"Team 1": 2, "Team 2": 1}
    own = sales.client("R1").get("/api/v1/sales/reports/clients").json()
    assert [(r["team"]["name"]["en"], r["total"]) for r in own] == [("Team 1", 1)]


# 3. which units they manage --------------------------------------------------------------------------------------


def test_managers_shape_only_their_own_part_of_the_structure(sales: SalesOrg) -> None:
    m1 = sales.client("M1")
    created = post(m1, "/api/v1/org/units", {"kind": "team", "name_en": "Team 1b", "parent_id": str(sales.units["G1"])})
    assert created.status_code == 201
    assert (
        post(
            m1, "/api/v1/org/units", {"kind": "team", "name_en": "Nope", "parent_id": str(sales.units["G2"])}
        ).status_code
        == 404
    )
    own = post(m1, f"/api/v1/org/units/{sales.units['G1']}/leaders", {"membership_id": str(sales.mid("TL1"))})
    assert problem_code(own) == "policy.forbidden"  # nobody appoints the leadership of a unit they lead
    steal = post(m1, f"/api/v1/org/units/{sales.units['T1']}/members", {"membership_id": str(sales.mid("R3"))})
    assert steal.status_code == 404  # R3 is in Group 2: both ends of a move must be the manager's
    assert (
        problem_code(
            post(
                sales.client("TL1"),
                "/api/v1/org/units",
                {"kind": "team", "name_en": "x", "parent_id": str(sales.units["T1"])},
            )
        )
        == "policy.forbidden"
    )


def test_the_structure_screen_shows_each_person_their_part(sales: SalesOrg) -> None:
    def names(who: str) -> dict[str, bool]:
        return {u["name_en"]: u["full"] for u in sales.client(who).get("/api/v1/org/units").json()}

    assert names("TL1") == {"Sales HQ": False, "Group 1": False, "Team 1": True}
    assert names("R1") == {"Sales HQ": False, "Group 1": False, "Team 1": False}  # own team's name only
    m1 = names("M1")
    assert m1["Group 1"]
    assert m1["Team 2"]
    assert "Team 3" not in m1
    members = sales.client("TL1").get(f"/api/v1/org/units/{sales.units['T2']}/members")
    assert members.status_code == 404


def test_the_people_directory_stays_within_ones_department(sales: SalesOrg) -> None:
    def emails(who: str) -> set[str]:
        return {p["member"]["email"] for p in sales.client(who).get("/api/v1/org/people").json()}

    team_leader = emails("TL1")
    assert sales.people["TL3"][0].email in team_leader  # a colleague to delegate to
    assert sales.people["N"][0].email not in team_leader  # Delivery is another department
    assert sales.people["N"][0].email not in emails("R1")


# 4. organizational changes ---------------------------------------------------------------------------------------


def test_a_representative_moving_teams_takes_their_records_by_default(sales: SalesOrg) -> None:
    owner = sales.client("DIR")
    moved = post(owner, f"/api/v1/org/units/{sales.units['T3']}/members", {"membership_id": str(sales.mid("R1"))})
    assert moved.status_code == 204
    assert "R1" not in visible(sales.client("TL1"))
    assert "R1" in visible(sales.client("TL3"))
    assert "R1" not in visible(sales.client("M1"))
    assert "R1" in visible(sales.client("M2"))
    assert visible(sales.client("R1")) == {"R1"}
    with tenant_context(sales.world.organization_id):
        history = list(UnitMembership.objects.filter(membership_id=sales.mid("R1")).order_by("starts_at"))
    assert [h.unit_id for h in history] == [sales.units["T1"], sales.units["T3"]]
    assert history[0].ends_at is not None  # the old placement is closed, not overwritten


def test_records_can_stay_with_the_old_team_when_a_representative_moves(sales: SalesOrg) -> None:
    owner = sales.client("DIR")
    post(
        owner,
        f"/api/v1/org/units/{sales.units['T3']}/members",
        {"membership_id": str(sales.mid("R1")), "records": "keep"},
    )
    assert "R1" in visible(sales.client("TL1"))
    assert "R1" not in visible(sales.client("TL3"))
    assert visible(sales.client("R1")) == {"R1"}  # the owner keeps their own records


def test_moving_a_team_to_another_manager_moves_its_visibility(sales: SalesOrg) -> None:
    refused = sales.client("M1").patch(
        f"/api/v1/org/units/{sales.units['T2']}", json.dumps({"parent_id": str(sales.units["G2"])}),
        content_type="application/json",
    )  # fmt: skip
    assert refused.status_code == 404  # Group 2 is not Manager 1's
    done = sales.client("DIR").patch(
        f"/api/v1/org/units/{sales.units['T2']}", json.dumps({"parent_id": str(sales.units["G2"])}),
        content_type="application/json",
    )  # fmt: skip
    assert done.status_code == 200
    assert visible(sales.client("M1")) == {"R1", "TL1"}
    assert visible(sales.client("M2")) == {"R2", "R3"}
    cycle = sales.client("DIR").patch(
        f"/api/v1/org/units/{sales.units['G2']}", json.dumps({"parent_id": str(sales.units["T2"])}),
        content_type="application/json",
    )  # fmt: skip
    assert problem_code(cycle) == "validation.invalid"


def test_a_vacant_team_stays_visible_to_its_manager(sales: SalesOrg) -> None:
    units = sales.client("DIR").get("/api/v1/org/units").json()
    lead = next(lead for u in units if u["id"] == str(sales.units["T1"]) for lead in u["leaders"])
    assert sales.client("DIR").delete(f"/api/v1/org/leaderships/{lead['id']}").status_code == 204
    assert visible(sales.client("TL1")) == {"TL1"}  # back to own records the moment the leadership ends
    assert visible(sales.client("M1")) == {"R1", "R2", "TL1"}


def test_delegation_is_time_boxed_and_cannot_be_passed_on(sales: SalesOrg) -> None:
    start = datetime(2027, 3, 1, 9, tzinfo=UTC)
    with clock.use_clock(clock.FrozenClock(start)) as frozen:
        tl1, tl3 = sales.client("TL1"), sales.client("TL3")
        ends = (start + timedelta(days=7)).isoformat()
        too_long = post(
            tl1,
            f"/api/v1/org/units/{sales.units['T1']}/delegations",
            {"membership_id": str(sales.mid("TL3")), "ends_at": (start + timedelta(days=31)).isoformat()},
        )
        assert problem_code(too_long) == "validation.invalid"
        given = post(
            tl1,
            f"/api/v1/org/units/{sales.units['T1']}/delegations",
            {"membership_id": str(sales.mid("TL3")), "ends_at": ends},
        )
        assert given.status_code == 201
        assert given.json()["kind"] == "delegate"
        assert visible(tl3) == {"R1", "TL1", "R3"}
        onward = post(
            tl3,
            f"/api/v1/org/units/{sales.units['T1']}/delegations",
            {"membership_id": str(sales.mid("R1")), "ends_at": ends},
        )
        assert problem_code(onward) == "policy.forbidden"  # a delegate cannot delegate further
        frozen.advance(timedelta(days=7, seconds=1))  # type: ignore[attr-defined]
        assert visible(tl3) == {"R3"}  # expired without anyone having to remember to revoke it


def test_ending_a_lead_ends_the_delegations_made_from_it(sales: SalesOrg) -> None:
    tl1 = sales.client("TL1")
    ends = (clock.now() + timedelta(days=3)).isoformat()
    post(
        tl1,
        f"/api/v1/org/units/{sales.units['T1']}/delegations",
        {"membership_id": str(sales.mid("TL3")), "ends_at": ends},
    )
    units = sales.client("DIR").get("/api/v1/org/units").json()
    lead = next(x for u in units if u["id"] == str(sales.units["T1"]) for x in u["leaders"] if x["kind"] == "lead")
    sales.client("DIR").delete(f"/api/v1/org/leaderships/{lead['id']}")
    assert visible(sales.client("TL3")) == {"R3"}


def test_a_unit_in_use_cannot_be_archived(sales: SalesOrg) -> None:
    response = sales.client("DIR").patch(
        f"/api/v1/org/units/{sales.units['T1']}", json.dumps({"archived": True}), content_type="application/json"
    )
    assert problem_code(response) == "conflict.in_use"


# 5. who may become a Sales Director -------------------------------------------------------------------------------


def test_the_sales_director_role_is_privileged(sales: SalesOrg) -> None:
    assert "sales_director" in PRIVILEGED_ROLES
    admin_identity, admin_id = add_member(sales.world.organization_id, "agency_admin")
    admin = sign_in(Client(), admin_identity, admin_id, sales.world.organization_id)
    granted = post(admin, f"/api/v1/memberships/{sales.mid('R1')}/roles", {"role": "sales_director"})
    assert problem_code(granted) == "policy.sod_violation"
