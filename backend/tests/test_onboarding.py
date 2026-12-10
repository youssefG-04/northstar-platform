"""S1.12 part 4: the onboarding wizard and template packs (S-02, workflow 2.5, journey J1; ADR-0050).

A new organization's Owner goes through five steps; three are found done from the organization's own records. A
template pack copies a starting catalogue (skills, positions, job roles, deliverable types, priced services and project
templates) through each context's own use cases, once, reusing anything already there by English name. The wizard
finishes once every step is done or skipped; the activation checklist follows the first approved week, invoice from an
agreement and client approval."""

import uuid
from typing import Any

import pytest
from django.test import Client

from contexts.commercial.application import catalogue
from contexts.delivery.application import deliverables, projects
from contexts.delivery.models import ClientReview
from contexts.iam.models import Identity, Membership
from contexts.iam.policy import Actor, load_actor
from contexts.iam.services import bootstrap_organization
from contexts.onboarding.domain.packs import PACKS, ROLES, SERVICES, contents
from contexts.onboarding.domain.steps import STEPS
from contexts.people.application import taxonomy
from contexts.resourcing.models import Timesheet
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import add_member, build_world, make_identity, sign_in
from tests.test_delivery import owner

pytestmark = pytest.mark.django_db
JSON = "application/json"
URL = "/api/v1/onboarding"


class Fresh:
    """An organization just created from the account page: its Owner and nothing else."""

    def __init__(self) -> None:
        self.identity: Identity = make_identity()
        organization, membership = bootstrap_organization("Papyrus Studio", self.identity)
        self.organization_id, self.membership_id = organization.id, membership.id
        self.client = sign_in(Client(), self.identity, membership.id, organization.id)

    def actor(self) -> Actor:
        return load_actor(Membership.objects.get(id=self.membership_id), mfa_enabled=True)


@pytest.fixture
def fresh() -> Fresh:
    return Fresh()


def mark(client: Client, step: str, value: str) -> Any:
    return client.put(f"{URL}/steps/{step}", {"mark": value}, content_type=JSON)


def test_S_02_a_new_organization_starts_with_every_step_open(fresh: Fresh) -> None:
    got = fresh.client.get(URL)
    assert got.status_code == 200, got.content
    body = got.json()
    assert body["steps"] == dict.fromkeys(STEPS, "open")
    assert (body["pack"], body["pack_applied_at"], body["finished_at"]) == ("", None, None)
    assert body["activation"] == {"approved_week": False, "agreement_invoice": False, "client_approval": False}
    assert [p["key"] for p in body["packs"]] == list(PACKS)
    social = body["packs"][0]
    assert {"en": "Social Media Management", "ar": "إدارة وسائل التواصل الاجتماعي"} in social["services"]
    assert social["templates"] == len(PACKS["social"].services)
    assert fresh.client.post(f"{URL}/finish").json()["code"] == "state.invalid_transition"


def test_workflow_2_5_a_pack_copies_a_working_catalogue_once(fresh: Fresh) -> None:
    applied = fresh.client.post(f"{URL}/pack", {"pack": "social"}, content_type=JSON)
    assert applied.status_code == 200, applied.content
    body = applied.json()
    c = contents("social")
    assert body["created"] == {
        "skills": len(c.skills), "positions": len(c.roles), "job_roles": len(c.roles),
        "deliverable_types": len(c.deliverable_types), "services": len(c.services), "templates": len(c.services),
    }  # fmt: skip
    assert (body["pack"], body["steps"]["pack"]) == ("social", "done")
    assert body["pack_applied_at"] is not None

    with tenant_context(fresh.organization_id):
        roles = {r.id: r.name_en for r in catalogue.list_job_roles()}
        assert set(roles.values()) == {ROLES[r][0] for r in c.roles}
        services = {s.name_en: s for s in catalogue.list_services()}
        social = services["Social Media Management"]
        assert (social.name_ar, social.unit) == ("إدارة وسائل التواصل الاجتماعي", "month")
        assert {roles[e.job_role_id] for e in social.effort} >= {"Social Media Specialist", "Graphic Designer"}
        [template] = [t for t in projects.list_templates() if t.name_en == "Social Media Management"]
        spec = SERVICES["social_media"]
        assert template.service_id == social.id
        assert [p["name_en"] for p in template.phases] == [s.name_en for s in spec.steps]
        assert {roles[uuid.UUID(str(t["job_role_id"]))] for p in template.phases for t in p["tasks"]} <= set(
            roles.values()
        )
        assert template.milestones[0]["offset_days"] == sum(s.days for s in spec.steps)
        types = {t.name_en: t for t in deliverables.list_types()}
        assert len(types["Content calendar"].fields) == 3
        positions = {p.name_en: p for p in taxonomy.list_positions()}
        assert len(positions["Media Buyer"].required_skill_ids) == 2
        assert AuditEvent.objects.filter(action="onboarding.pack_applied").count() == 1

    again = fresh.client.post(f"{URL}/pack", {"pack": "full"}, content_type=JSON)
    assert again.json()["code"] == "state.invalid_transition"
    assert fresh.client.post(f"{URL}/pack", {"pack": "nope"}, content_type=JSON).status_code == 422
    with tenant_context(fresh.organization_id):
        assert len(catalogue.list_services()) == len(c.services)  # nothing copied twice


def test_workflow_2_5_records_already_there_are_reused_by_name(fresh: Fresh) -> None:
    with tenant_context(fresh.organization_id):
        actor = fresh.actor()
        design = taxonomy.save_skill(actor, None, {"name_en": "design", "category": "Ours"})
        taxonomy.save_position(actor, None, {"name_en": "Graphic Designer", "required_skill_ids": [str(design.id)]})
        mine = catalogue.save_job_role(actor, None, {"name_en": "Graphic designer"})
    body = fresh.client.post(f"{URL}/pack", {"pack": "creative"}, content_type=JSON).json()
    c = contents("creative")
    assert body["created"]["skills"] == len(c.skills) - 1
    assert body["created"]["positions"] == len(c.roles) - 1
    assert body["created"]["job_roles"] == len(c.roles) - 1
    with tenant_context(fresh.organization_id):
        named = [r for r in catalogue.list_job_roles() if r.name_en.lower() == "graphic designer"]
        assert [r.id for r in named] == [mine.id]
        branding = {s.name_en: s for s in catalogue.list_services()}[SERVICES["branding"].name_en]
        assert mine.id in {e.job_role_id for e in branding.effort}
        assert [s.category for s in taxonomy.list_skills() if s.name_en.lower() == "design"] == ["Ours"]


def test_S_02_steps_are_marked_and_finishing_needs_every_one(fresh: Fresh) -> None:
    assert mark(fresh.client, "import", "skipped").json()["steps"]["import"] == "skipped"
    assert mark(fresh.client, "import", "open").json()["steps"]["import"] == "open"
    assert mark(fresh.client, "nowhere", "done").status_code == 422
    assert mark(fresh.client, "import", "maybe").status_code == 422
    for step in STEPS[:-1]:
        mark(fresh.client, step, "skipped")
    assert fresh.client.post(f"{URL}/finish").json()["code"] == "state.invalid_transition"
    mark(fresh.client, "integrations", "skipped")
    finished = fresh.client.post(f"{URL}/finish")
    assert finished.status_code == 200, finished.content
    at = finished.json()["finished_at"]
    assert at is not None
    assert fresh.client.post(f"{URL}/finish").json()["finished_at"] == at  # once
    with tenant_context(fresh.organization_id):
        actions = list(AuditEvent.objects.filter(action__startswith="onboarding.").values_list("action", flat=True))
    assert actions.count("onboarding.finished") == 1
    assert actions.count("onboarding.step_marked") == 7


def test_S_02_steps_are_found_done_from_the_organizations_records() -> None:
    world = build_world("Onboarding")
    body = owner(world).get(URL).json()
    # a legal entity exists and people were invited; no pack was applied
    assert (body["steps"]["entity"], body["steps"]["invites"], body["steps"]["pack"]) == ("done", "done", "open")
    assert mark(owner(world), "entity", "skipped").json()["steps"]["entity"] == "done"  # found beats marked
    assert body["activation"] == {"approved_week": False, "agreement_invoice": True, "client_approval": False}
    with tenant_context(world.organization_id):
        Timesheet.objects.filter(id=world.timesheet_id).update(status="approved")
        ClientReview.objects.filter(id=world.client_review_id).update(status="approved")
    assert all(owner(world).get(URL).json()["activation"].values())


def test_only_whoever_manages_the_settings_onboards(fresh: Fresh) -> None:
    member, member_id = add_member(fresh.organization_id, "team_member")
    team = sign_in(Client(), member, member_id, fresh.organization_id)
    assert team.get(URL).status_code == 403
    assert team.post(f"{URL}/pack", {"pack": "social"}, content_type=JSON).status_code == 403
    assert mark(team, "import", "skipped").status_code == 403
    assert team.post(f"{URL}/finish").status_code == 403
    admin, admin_id = add_member(fresh.organization_id, "agency_admin")
    assert sign_in(Client(), admin, admin_id, fresh.organization_id).get(URL).status_code == 200
