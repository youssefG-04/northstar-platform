"""S1.12 part 5b: importing a legacy agency's CRM and commercial records (FR-MIG-01, N-24; ADR-0051).

Clients, contacts, leads, the pipeline, opportunities, activities, sales targets, services, proposals and agreements
are loaded with the people (part 5a), through the CRM's and the commercial module's own field rules. A refused optional
value is cleared and reported; a record that cannot exist without what was refused is kept aside with its dependants.
After loading, every record is counted as loaded or kept aside, agreement values are reconciled by currency and every
proposal's total against the legacy one."""

import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.test import Client

from contexts.commercial.application import legacy as commercial_legacy
from contexts.commercial.models import Agreement, AgreementLine, AgreementVersion, BillingItem, Proposal, Service
from contexts.crm.models import Activity, Company, Contact, Lead, Opportunity, Pipeline, SalesTarget
from contexts.iam.models import Identity
from contexts.migration.application import importer
from contexts.migration.domain.interchange import AGREEMENTS_ITEM
from contexts.migration.models import LegacyImport
from contexts.org.models import UnitMembership
from kernel.tenancy import tenant_context
from tests.legacy_interchange import Legacy, imported
from tests.support import sign_in

pytestmark = pytest.mark.django_db


@pytest.fixture
def legacy(tmp_path: Path) -> Legacy:
    return Legacy(tmp_path / "interchange")


def test_FR_MIG_01_the_sales_book_is_imported_as_it_was(legacy: Legacy) -> None:
    imported(legacy)
    s, m = legacy.s, legacy.m
    with tenant_context(uuid.UUID(legacy.org)):
        # companies: an invalid e-mail cleared, a second "Nile Foods" told apart, the nameless one kept aside
        companies = {str(c.id): c for c in Company.objects.all()}
        assert sorted(c.name_en for c in companies.values()) == ["Delta Bank", "Nile Foods", "Nile Foods (2)"]
        nile, delta = companies[s["c_nile"]], companies[s["c_delta"]]
        assert (nile.domain, nile.lifecycle, delta.email) == ("nilefoods.example", "client", "")
        assert nile.created_at == datetime(2026, 3, 1, 8, tzinfo=UTC)
        home = UnitMembership.objects.get(membership_id=m["lead"]).unit_id
        assert nile.owning_unit_id == home  # credited to the owner's home unit (ADR-0029)
        # contacts: an e-mail another contact holds is cleared, with the channel that needed it
        contacts = {str(k.id): k for k in Contact.objects.all()}
        assert set(contacts) == {s["k_hana"], s["k_omar"]}
        assert (contacts[s["k_omar"]].email, contacts[s["k_omar"]].preferred_channel) == ("", "")
        assert "role Primary campaign contact" in contacts[s["k_hana"]].notes
        # leads: the agency's own statuses mapped, what Northstar has no field for kept in the notes
        leads = {str(le.id): le for le in Lead.objects.all()}
        assert [leads[s[k]].status for k in ("l_won", "l_meeting", "l_lost")] == [
            "converted", "qualified", "disqualified",
        ]  # fmt: skip
        assert str(leads[s["l_won"]].converted_opportunity_id) == s["o_won"]
        assert {le.priority for le in leads.values()} == {"high"}
        meeting = leads[s["l_meeting"]].notes
        assert "From the legacy platform: status Meeting Scheduled; qualification Qualified; score 72" in meeting
        assert str(leads[s["l_lost"]].owner_id) == m["gone"]  # a record keeps its owner, even one who left
        # the pipeline and opportunities, won and lost ones closed and credited, the won one converted
        pipeline = Pipeline.objects.get()
        assert pipeline.is_default
        opportunities = {str(o.id): o for o in Opportunity.objects.select_related("stage")}
        won, open_, lost = (opportunities[s[k]] for k in ("o_won", "o_open", "o_lost"))
        assert (won.stage.outcome, str(won.closed_owner_id), str(won.lead_id)) == ("won", m["lead"], s["l_won"])
        assert (str(won.agreement_ref), won.converted_at is not None) == (s["ag_nile"], True)
        assert (open_.probability, open_.closed_owner_id, lost.lost_reason) == (60, None, "Chose an incumbent")
        # activities: local due times, an unknown kind as a task, one with nothing left to link to kept aside
        activities = {str(a.id): a for a in Activity.objects.all()}
        assert set(activities) == {s["a_meet"], s["a_chat"]}
        assert activities[s["a_meet"]].due_at == datetime(2026, 11, 20, 9, tzinfo=UTC)  # 11:00 in Cairo
        assert (activities[s["a_chat"]].kind, activities[s["a_chat"]].status) == ("task", "done")
        targets = sorted((t.amount_minor, t.unit_id is not None) for t in SalesTarget.objects.all())
        assert targets == [(4_000_000, False), (10_000_000, True)]
        # services, proposals (one number for both versions; the legacy discount kept to the minor unit)
        assert {(sv.name_en, sv.unit, sv.archived_at is None) for sv in Service.objects.all()} == {
            ("Social media", "item", True), ("Branding", "item", False),
        }  # fmt: skip
        v1, v2 = Proposal.objects.get(id=s["p_v1"]), Proposal.objects.get(id=s["p_v2"])
        assert (v1.number == v2.number, v1.number.startswith("CM-PR-"), v2.version, str(v2.parent_id)) == (
            True, True, 2, s["p_v1"],
        )  # fmt: skip
        assert (v1.status, v2.status, v2.issue_date) == ("declined", "accepted", date(2026, 3, 20))
        assert (v2.gross_minor, v2.discount_minor, v2.tax_minor, v2.total_minor) == (5_555_555, 555_555, 0, 5_000_000)
        assert str(v2.company_id) == s["c_nile"]
        # agreements: one approved version, lines from the accepted proposal when they add up
        nile_ag = Agreement.objects.get(id=s["ag_nile"])
        assert (str(nile_ag.proposal_id), str(nile_ag.opportunity_id), nile_ag.status) == (
            s["p_v2"],
            s["o_won"],
            "active",
        )
        version = AgreementVersion.objects.get(agreement=nile_ag)
        assert (version.status, version.total_minor, version.renewal_notice_days) == ("approved", 5_000_000, 30)
        assert AgreementLine.objects.filter(version=version).count() == 2
        delta_ag = Agreement.objects.get(id=s["ag_delta"])
        assert (delta_ag.kind, AgreementLine.objects.filter(version__agreement=delta_ag).count()) == ("retainer", 1)
        # the billing schedule on the current version; what imported invoices billed is settled (part 5d)
        assert BillingItem.objects.filter(version__agreement=nile_ag).count() == 2
        # what was changed or kept aside is in the review queue
        details = [r["detail"] for r in LegacyImport.objects.get().review]
        for expected in ("email 'not-an-email' is not valid", "email 'hana@nilefoods.example' is held by another",
                         "imported as 'Nile Foods (2)'", "kept aside: name_en: name_required",
                         "kept aside: its company was kept aside", "kept aside: none of its records",
                         "retainer agreements were imported without a monthly fee", "2 billing schedule items imported",
                         "activity kind 'whatsapp' imported as a task"):  # fmt: skip
            assert any(expected in d for d in details), expected


def test_FR_MIG_01_imported_sales_records_read_like_any_other(legacy: Legacy) -> None:
    imported(legacy)
    owner = Identity.objects.get(email="owner@cairo.test")
    TOTP.activate(owner, generate_totp_secret())
    client = sign_in(Client(), owner, uuid.UUID(legacy.m["owner"]), uuid.UUID(legacy.org))
    opportunities = client.get("/api/v1/opportunities").json()["items"]
    assert len(opportunities) == 3
    won = next(o for o in opportunities if o["id"] == legacy.s["o_won"])
    assert won["frozen"]  # converted to an agreement: company, stage and value stay as they were (L-5)
    agreement = client.get(f"/api/v1/agreements/{legacy.s['ag_nile']}").json()
    assert (agreement["status"], agreement["number"][:6]) == ("active", "CM-AG-")
    board = client.get("/api/v1/pipeline/board").json()
    assert [c["stage"]["name"]["en"] for c in board["columns"]][:2] == ["Qualification", "Proposal"]


def test_N_24_a_commercial_difference_rolls_the_import_back(legacy: Legacy, monkeypatch: pytest.MonkeyPatch) -> None:
    real = commercial_legacy.totals

    def short() -> commercial_legacy.Totals:
        t = real()
        return commercial_legacy.Totals(t.counts, {k: v - 1 for k, v in t.agreement_value.items()}, t.proposal_totals)

    monkeypatch.setattr(commercial_legacy, "totals", short)
    with pytest.raises(importer.ReconciliationFailed) as failed:
        imported(legacy)
    assert [r["item"] for r in failed.value.outcome.reconciliation if r["status"] == "FAIL"] == [AGREEMENTS_ITEM]
    with tenant_context(uuid.UUID(legacy.org)):
        assert not Company.objects.exists()
