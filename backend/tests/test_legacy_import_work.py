"""S1.12 part 5c: importing a legacy agency's delivery and time (FR-MIG-01, N-24; ADR-0051).

Project templates, deliverable types, projects with their members, milestones and risks, tasks and their
dependencies, deliverables, campaigns, timesheets and time entries are loaded after the sales book (part 5b). Nothing
re-runs a workflow: work that was waiting for a review is imported one step back, for its people to send again. After
loading, every record is counted as loaded or kept aside, and the time logged, the project budgets and the client
media spend are reconciled against the legacy totals."""

import uuid
from datetime import date
from pathlib import Path

import pytest
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.test import Client

from contexts.delivery.models import (
    Campaign,
    Deliverable,
    DeliverableType,
    DeliverableVersion,
    Milestone,
    Project,
    ProjectMember,
    ProjectTemplate,
    Risk,
    Task,
    TaskDependency,
)
from contexts.iam.models import Identity
from contexts.migration.application import importer
from contexts.migration.domain.interchange import TIME_ITEM
from contexts.migration.models import HeldRecord, LegacyImport
from contexts.resourcing.application import legacy as time_legacy
from contexts.resourcing.models import TimeEntry, Timesheet
from kernel.tenancy import tenant_context
from tests.legacy_interchange import Legacy, imported
from tests.support import sign_in

pytestmark = pytest.mark.django_db


@pytest.fixture
def legacy(tmp_path: Path) -> Legacy:
    return Legacy(tmp_path / "interchange")


def test_FR_MIG_01_delivery_and_time_are_imported_as_they_were(legacy: Legacy) -> None:
    outcome = imported(legacy)
    s, m, w = legacy.s, legacy.m, legacy.w
    with tenant_context(uuid.UUID(legacy.org)):
        # a template's workflow steps are its phases; nothing is built from it
        template = ProjectTemplate.objects.get()
        assert [ph["name_en"] for ph in template.phases] == ["Strategy", "Production"]
        # projects: numbered by start date, billable only on their own client's agreement, the client's one kept aside
        projects = {str(p.id): p for p in Project.objects.all()}
        assert set(projects) == {w["pj_nile"], w["pj_delta"], w["pj_internal"]}
        nile, delta, internal = (projects[w[k]] for k in ("pj_nile", "pj_delta", "pj_internal"))
        assert [nile.number, delta.number, internal.number] == ["PJ-2026-0001", "PJ-2026-0002", "PJ-2026-0003"]
        assert (nile.billable, str(nile.agreement_id), str(nile.manager_id)) == (True, s["ag_nile"], m["lead"])
        assert (delta.billable, delta.agreement_id, delta.status, delta.due_date) == (
            False, None, "closed", date(2026, 9, 1),
        )  # fmt: skip
        assert (str(internal.manager_id), internal.company_id, internal.status) == (m["owner"], None, "on_hold")
        assert "From the legacy platform: priority high; estimate 180 hours" in nile.description
        # members: a person listed twice once, the risk owner added; milestones and risks as they were
        members = {str(pm.membership_id): pm.responsibility for pm in ProjectMember.objects.filter(project=nile)}
        assert members == {m["member"]: "Designer (campaigns)", m["lead"]: "Designer (campaigns)",
                           m["hr"]: "Risk owner"}  # fmt: skip
        assert sorted(Milestone.objects.filter(project=nile).values_list("done", flat=True)) == [False, True]
        risks = {str(r.id): r for r in Risk.objects.all()}
        assert (risks[w["rk_open"]].severity, risks[w["rk_open"]].closed, risks[w["rk_mitigated"]].closed) == (
            "high", False, True,
        )  # fmt: skip
        # tasks: waiting for approval and blocked ones in progress, nobody's in the backlog, the legacy facts kept
        tasks = {str(t.id): t for t in Task.objects.all()}
        assert w["tk_blank"] not in tasks
        assert [tasks[w[k]].status for k in ("tk_done", "tk_review", "tk_blocked", "tk_nobody", "tk_internal")] == [
            "done", "in_progress", "in_progress", "backlog", "to_do",
        ]  # fmt: skip
        assert tasks[w["tk_done"]].priority == "urgent"
        assert str(tasks[w["tk_internal"]].team_id) == legacy.i["t_design"]
        blocked = tasks[w["tk_blocked"]].description
        assert "status blocked; complexity 2; quality score 90; actual 7 hours; delay: Client review moved" in blocked
        assert list(TaskDependency.objects.values_list("task_id", "depends_on_id")) == [
            (uuid.UUID(w["tk_review"]), uuid.UUID(w["tk_done"])),
        ]  # fmt: skip
        # deliverables: in review comes back as a draft with its link; a decision keeps its last review, never the
        # contributor's own; changes requested open the next version; an unknown kind gets a type
        deliverables = {str(d.id): d for d in Deliverable.objects.all()}
        assert w["dv_blank"] not in deliverables
        review, approved, changes = (deliverables[w[k]] for k in ("dv_review", "dv_approved", "dv_changes"))
        first = DeliverableVersion.objects.get(deliverable=review, number=1)
        assert (review.status, first.link, first.submitted_at) == ("draft", "https://assets.example/dv_review", None)
        assert (
            first.note
            == "Complete the approved asset.\n\nFrom the legacy platform: publish at 2026-11-25 15:00; legacy version 1"
        )
        decided = DeliverableVersion.objects.get(deliverable=approved, number=1)
        assert (approved.status, decided.decision, str(decided.reviewer_id)) == ("approved", "approved", m["lead"])
        assert decided.review_comment == "Reviewed (rv_last)."
        assert (changes.status, changes.current_version) == ("changes_requested", 2)
        assert DeliverableVersion.objects.get(deliverable=changes, number=1).reviewer_id is None
        design = DeliverableType.objects.get(id=w["dt_design"])
        assert [(f["key"], f["required"]) for f in design.fields] == [
            ("design_rationale", True), ("brief_compliance", True), ("revision_notes", False),
        ]  # fmt: skip
        assert review.values == {"design_rationale": "Bold.", "revision_notes": "None yet."}
        assert deliverables[w["dv_unknown"]].deliverable_type.name_en == "Podcast"
        assert str(deliverables[w["dv_unknown"]].contributor_id) == m["lead"]  # nobody named: the project manager
        # campaigns: an active one past its end says why; the client's kept aside
        campaigns = {str(c.id): c for c in Campaign.objects.all()}
        assert set(campaigns) == {w["cp_nile"], w["cp_old"]}
        assert (campaigns[w["cp_nile"]].channels, campaigns[w["cp_nile"]].extension_reason) == (["Instagram"], "")
        assert campaigns[w["cp_old"]].extension_reason == "Still active in the legacy platform on 2026-12-09"
        # time: weeks approved by nobody; the same day's records added; billable only on a billable project
        sheets = {str(t.id): t for t in Timesheet.objects.all()}
        assert set(sheets) == {w["ts_member"], w["ts_lead"]}
        assert {(t.status, t.decided_by_id) for t in sheets.values()} == {("approved", None)}
        entries = {str(e.id): e for e in TimeEntry.objects.all()}
        assert set(entries) == {w["te_1"], w["te_3"]}
        assert (entries[w["te_1"]].minutes, entries[w["te_1"]].billable, entries[w["te_1"]].note) == (
            240, True, "Work te_1.; Work te_2.",
        )  # fmt: skip
        assert (entries[w["te_3"]].billable, entries[w["te_3"]].cost_minor_per_hour) == (False, None)
        # kept aside: what cannot be loaded, the legacy reviews, and what Northstar has no place for yet
        held = {e: HeldRecord.objects.filter(entity=e).count() for e in (
            "delivery.projects", "delivery.project_members", "delivery.milestones", "delivery.tasks",
            "delivery.task_dependencies", "delivery.deliverables", "delivery.deliverable_reviews",
            "delivery.project_budgets", "results.campaigns", "results.campaign_results", "resourcing.timesheets",
            "resourcing.time_entries",
        )}  # fmt: skip
        assert held == {
            "delivery.projects": 1, "delivery.project_members": 2, "delivery.milestones": 1, "delivery.tasks": 1,
            "delivery.task_dependencies": 1, "delivery.deliverables": 1, "delivery.deliverable_reviews": 3,
            "delivery.project_budgets": 3, "results.campaigns": 1, "results.campaign_results": 2,
            "resourcing.timesheets": 1, "resourcing.time_entries": 3,
        }  # fmt: skip
        details = [r["detail"] for r in LegacyImport.objects.get().review]
        for expected in ("projects were imported as not billable", "deadline before their start",
                         "cannot manage projects with their imported role", "no manager among the imported people",
                         "waiting for the quality approval", "waiting for review in the legacy platform",
                         "reviewed by their own contributor", "deliverable types created for the kinds",
                         "were added as optional to: Design draft", "project budgets in money are kept aside",
                         "media spend and results are kept aside", "added to the same person's time",
                         "imported as not billable", "task status 'blocked' imported as in_progress (1 records)",
                         "risk severity 'critical' imported as high (1 records)", "imported approved"):  # fmt: skip
            assert any(expected in d for d in details), expected
    assert {r["item"]: r["after"] for r in outcome.reconciliation}[TIME_ITEM] == 1_980


def test_FR_MIG_01_imported_work_reads_like_any_other(legacy: Legacy) -> None:
    imported(legacy)
    owner = Identity.objects.get(email="owner@cairo.test")
    TOTP.activate(owner, generate_totp_secret())
    client = sign_in(Client(), owner, uuid.UUID(legacy.m["owner"]), uuid.UUID(legacy.org))
    w = legacy.w
    assert len(client.get("/api/v1/projects").json()) == 3
    project = client.get(f"/api/v1/projects/{w['pj_nile']}").json()
    assert (project["number"], len(project["milestones"]), len(project["risks"])) == ("PJ-2026-0001", 2, 2)
    deliverable = client.get(f"/api/v1/deliverables/{w['dv_changes']}").json()
    assert (deliverable["status"], deliverable["current_version"]) == ("changes_requested", 2)
    sheet = client.get(f"/api/v1/timesheets/{w['ts_member']}").json()
    assert sheet["status"] == "approved"
    assert len(client.get("/api/v1/campaigns").json()) == 2


def test_N_24_a_time_difference_rolls_the_import_back(legacy: Legacy, monkeypatch: pytest.MonkeyPatch) -> None:
    real = time_legacy.minutes_logged
    monkeypatch.setattr(time_legacy, "minutes_logged", lambda: real() - 1)
    with pytest.raises(importer.ReconciliationFailed) as failed:
        imported(legacy)
    assert [r["item"] for r in failed.value.outcome.reconciliation if r["status"] == "FAIL"] == [TIME_ITEM]
    with tenant_context(uuid.UUID(legacy.org)):
        assert not Project.objects.exists()
