"""S1.12 part 5d: importing a legacy agency's invoices, payments and billing schedules (FR-MIG-01, N-24; ADR-0051).

Legacy invoices come as they were, issued ones frozen as Northstar freezes them (L-13, N-7) without being sent to the
tax authority; payments come with their method unknown and their agreement in the note, allocated where the legacy
allocated them. Each agreement's billing schedule is loaded on its current version, settled against the imported
issued invoices so nothing is billed twice. Legacy project costs stay aside until vendor bills (R2). After loading,
every record is counted as loaded or kept aside, and payments, invoices and billing schedules are reconciled against
the legacy totals."""

import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.db import DatabaseError, transaction
from django.test import Client

from contexts.billing.application import legacy as billing_legacy
from contexts.billing.models import Allocation, EInvoice, Invoice, InvoiceLine, Payment
from contexts.commercial.application import billing as commercial_billing
from contexts.commercial.models import Agreement, BillingItem
from contexts.iam.models import Identity
from contexts.migration.application import importer
from contexts.migration.domain.interchange import INVOICES_ITEM, PAYMENTS_ITEM, SCHEDULES_ITEM
from contexts.migration.models import HeldRecord, LegacyImport
from kernel.tenancy import tenant_context
from tests.legacy_interchange import Legacy, imported
from tests.support import sign_in

pytestmark = pytest.mark.django_db


@pytest.fixture
def legacy(tmp_path: Path) -> Legacy:
    return Legacy(tmp_path / "interchange")


def test_FR_MIG_01_invoices_payments_and_schedules_are_imported_as_they_were(legacy: Legacy) -> None:
    outcome = imported(legacy)
    s, f = legacy.s, legacy.f
    with tenant_context(uuid.UUID(legacy.org)):
        # invoices: issued ones frozen with their legacy number, a cancelled one void and a draft a draft, no tax
        invoices = {str(i.id): i for i in Invoice.objects.all()}
        assert set(invoices) == {f["inv_paid"], f["inv_void"], f["inv_draft"]}
        paid, void, draft = (invoices[f[k]] for k in ("inv_paid", "inv_void", "inv_draft"))
        assert (paid.status, paid.number, paid.issue_date, paid.due_date) == (
            "issued", "INV-001", date(2026, 5, 1), date(2026, 6, 30),
        )  # fmt: skip
        assert (paid.net_minor, paid.tax_minor, paid.total_minor) == (2_500_000, 0, 2_500_000)
        assert (paid.base_currency, paid.fx_rate, paid.base_total_minor) == ("EGP", Decimal(1), 2_500_000)
        assert (paid.parties["buyer"]["name_en"], paid.issued_by_id) == ("Nile Foods", None)
        assert not EInvoice.objects.exists()  # never sent to the tax authority
        assert (void.status, void.number, draft.status, draft.issue_date) == ("void", "", "draft", None)
        line = InvoiceLine.objects.get(invoice=paid)
        assert (line.kind, line.tax_code_id, line.total_minor) == ("manual", None, 2_500_000)
        assert line.reason == f"{billing_legacy.REASON}; Sent by courier."
        assert "legacy number INV-002" in InvoiceLine.objects.get(invoice=void).reason
        # an issued invoice never changes (L-13)
        with pytest.raises(DatabaseError), transaction.atomic():
            Invoice.objects.filter(id=paid.id).update(total_minor=1, net_minor=1)
        # payments: method unknown, the agreement in the note, references given or told apart
        payments = {str(p.id): p for p in Payment.objects.all()}
        assert set(payments) == {f["pay_1"], f["pay_blank_ref"], f["pay_same_ref"], f["pay_delta"]}
        assert {p.method for p in payments.values()} == {"other"}
        number = Agreement.objects.get(id=s["ag_nile"]).number
        assert payments[f["pay_1"]].note == f"First installment.; agreement {number}"
        assert [payments[f[k]].reference for k in ("pay_1", "pay_blank_ref", "pay_same_ref", "pay_delta")] == [
            "TRX-1", "LEGACY-pay_blank_ref", "TRX-1 (2)", "TRX-1",
        ]  # fmt: skip
        assert list(Allocation.objects.values_list("payment_id", "invoice_id", "amount_minor")) == [
            (uuid.UUID(f["pay_1"]), paid.id, 2_500_000),
        ]  # fmt: skip
        # the billing schedule: the first half settled by the imported invoice, the second open at the agreement's end
        items = list(BillingItem.objects.filter(version__agreement_id=s["ag_nile"]).order_by("due_date"))
        assert [(i.due_date, i.amount_minor, i.billed_ref, i.description) for i in items] == [
            (date(2026, 4, 1), 2_500_000, paid.id, "50% on approval"),
            (date(2027, 3, 31), 2_500_000, None, "50% on delivery"),
        ]  # fmt: skip
        [billable] = commercial_billing.billable_agreements([uuid.UUID(s["ag_nile"])])
        assert [i.id for i in billable.items] == [items[1].id]  # never billed twice
        # kept aside: a number used twice, no exchange rate, a client not imported, and the project costs
        held = {e: {h.record_id for h in HeldRecord.objects.filter(entity=e)} for e in (
            "finance.invoices", "finance.payments", "finance.payment_allocations", "finance.project_costs",
        )}  # fmt: skip
        assert held == {
            "finance.invoices": {uuid.UUID(f["inv_twice"]), uuid.UUID(f["inv_usd"])},
            "finance.payments": {uuid.UUID(f["pay_nobody"])}, "finance.payment_allocations": {uuid.UUID(f["al_twice"])},
            "finance.project_costs": {uuid.UUID(f["cost"])},
        }  # fmt: skip
        details = [r["detail"] for r in LegacyImport.objects.get().review]
        for expected in ("kept aside: a second issued invoice numbered 'INV-001'",
                         "kept aside: no exchange rate from USD to EGP", "1 issued, 1 draft and 1 void legacy invoices",
                         "imported with the method 'other'", "1 legacy payments had no reference",
                         "repeated another payment's reference", "client's credit",
                         f"agreement {number}: 2 billing schedule items imported, 1 settled by imported invoices; "
                         "EGP 25,000.00 open", "payments received on it: EGP 38,000.00",
                         "1 legacy project costs (EGP 5,833.33) are kept aside until vendor bills"):  # fmt: skip
            assert any(expected in d for d in details), expected
    items_by_name = {r["item"]: r for r in outcome.reconciliation}
    assert {i: items_by_name[i]["status"] for i in (PAYMENTS_ITEM, INVOICES_ITEM, SCHEDULES_ITEM)} == {
        PAYMENTS_ITEM: "PASS", INVOICES_ITEM: "PASS", SCHEDULES_ITEM: "PASS",
    }  # fmt: skip
    assert items_by_name[INVOICES_ITEM]["after"] == {"EGP": 4_200_000, "USD": 50_000}
    assert outcome.reconciled


def test_FR_MIG_01_imported_invoices_and_payments_read_like_any_other(legacy: Legacy) -> None:
    imported(legacy)
    owner = Identity.objects.get(email="owner@cairo.test")
    TOTP.activate(owner, generate_totp_secret())
    client = sign_in(Client(), owner, uuid.UUID(legacy.m["owner"]), uuid.UUID(legacy.org))
    invoice = client.get(f"/api/v1/invoices/{legacy.f['inv_paid']}").json()
    assert (invoice["status"], invoice["number"], invoice["total_minor"]) == ("issued", "INV-001", 2_500_000)
    assert len(client.get("/api/v1/invoices").json()) == 3
    assert len(client.get("/api/v1/payments").json()) == 4
    assert client.get(f"/api/v1/invoices/{legacy.f['inv_paid']}/pdf").status_code == 200
    assert client.get("/api/v1/receivables").status_code == 200


def test_N_24_a_payments_difference_rolls_the_import_back(legacy: Legacy, monkeypatch: pytest.MonkeyPatch) -> None:
    real = billing_legacy.totals

    def short() -> tuple[dict[str, int], dict[str, int]]:
        paid, invoiced = real()
        return {c: v - 1 for c, v in paid.items()}, invoiced

    monkeypatch.setattr(billing_legacy, "totals", short)
    with pytest.raises(importer.ReconciliationFailed) as failed:
        imported(legacy)
    assert [r["item"] for r in failed.value.outcome.reconciliation if r["status"] == "FAIL"] == [PAYMENTS_ITEM]
    with tenant_context(uuid.UUID(legacy.org)):
        assert not Payment.objects.exists()
