"""S1.7b: payments and what clients owe (L-14), credit notes (N-9, SOD-5)."""

import threading
import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.db import Error, connections, transaction
from django.test import Client

from contexts.billing.application import invoices, payments
from contexts.billing.domain.lines import Amounts, part_of
from contexts.billing.models import Allocation, CreditNote, Invoice, Payment
from kernel.problems import Problem
from kernel.tenancy import tenant_context
from tests.support import World, build_world, committed_orgs, problem_code
from tests.test_billing import drafted, invoice, issue, pdf_text, run, today
from tests.test_delivery import as_owner, person, send

pytestmark = pytest.mark.django_db


@pytest.fixture
def world() -> World:
    return build_world("Payments")


def issued(world: World) -> tuple[Client, Any]:
    """The whole fixed fee (17,100.00), issued today."""
    client, view = drafted(world)
    return client, issue(client, view["id"], view["version"]).json()


def pay(client: Client, view: dict[str, Any], amount: int, *allocated: int, reference: str = "") -> Any:
    body = {"company_id": view["company_id"], "currency": "EGP", "amount_minor": amount,
            "received_on": today().isoformat(), "reference": reference or uuid.uuid4().hex,
            "allocations": [{"invoice_id": view["id"], "amount_minor": a} for a in allocated]}  # fmt: skip
    return send(client, "POST", "/api/v1/payments", body)


def credit(client: Client, view: dict[str, Any], **body: Any) -> Any:
    path = f"/api/v1/invoices/{view['id']}/credit-notes"
    return send(client, "POST", path, {"reason": "Agreed", **body}, f'"{view["version"]}"')


def codes(response: Any) -> list[str]:
    return [e["code"] for e in response.json()["errors"]]


def test_credited_parts_of_a_line_add_up_to_it_exactly() -> None:
    for net, tax in ((10_000, 1_400), (33_333, 4_667), (1, 0), (7, 1)):
        left = Amounts(net, tax, net + tax)
        while left.total_minor:
            part = part_of(left, (left.total_minor + 2) // 3, 1400)
            assert part.net_minor + part.tax_minor == part.total_minor
            left = Amounts(*(a - b for a, b in zip(
                (left.net_minor, left.tax_minor, left.total_minor),
                (part.net_minor, part.tax_minor, part.total_minor), strict=True,
            )))  # fmt: skip
            assert min(left.net_minor, left.tax_minor) >= 0
        assert left == Amounts(0, 0, 0)


def test_L_14_payments_never_exceed_what_an_invoice_owes(world: World) -> None:
    client, view = issued(world)
    refused = pay(client, view, 2_000_000, 1_710_001)
    assert (codes(refused), refused.json()["rule"]) == (["above_balance"], "L-14")
    assert codes(pay(client, view, 1_000, 1_001)) == ["above_payment"]
    first = pay(client, view, 1_000_000, 900_000, reference="TRX-9")
    assert (first.status_code, first.json()["left_minor"]) == (201, 100_000)
    assert codes(pay(client, view, 1_000_000, reference="TRX-9")) == ["payment_recorded"]  # the same transfer
    assert codes(pay(client, view, 900_000, 810_001)) == ["above_balance"]
    body = invoice(client, view["id"])
    assert (body["paid_minor"], body["owed_minor"], body["payments"][0]["reference"]) == (900_000, 810_000, "TRX-9")
    # The rest of the payment settles more later; a returned cheque makes everything owed again.
    path = f"/api/v1/payments/{first.json()['id']}"
    more = send(client, "PUT", f"{path}/allocations",
                {"allocations": [{"invoice_id": view["id"], "amount_minor": 1_000_000}]}, '"1"')  # fmt: skip
    assert more.json()["left_minor"] == 0
    cancelled = send(client, "POST", f"{path}/cancel", {"reason": "Returned by the bank"}, '"2"')
    assert (cancelled.json()["void_reason"], cancelled.json()["allocations"]) == ("Returned by the bank", [])
    assert invoice(client, view["id"])["owed_minor"] == 1_710_000
    assert pay(client, view, 1_000_000, reference="TRX-9").status_code == 201  # recorded again, correctly
    # The database refuses it too, whatever the application does.
    with tenant_context(world.organization_id):
        payment = Payment.objects.create(
            legal_entity_id=world.legal_entity_id, company_id=view["company_id"], currency="EGP", reference="X",
            amount_minor=9_000_000, received_on=today(), method="cash", created_by_id=world.owner_membership_id,
        )  # fmt: skip
        for amount in (1_710_001, 9_000_001):
            with pytest.raises(Error, match="L-14"), transaction.atomic():
                Allocation.objects.create(payment=payment, invoice_id=view["id"], amount_minor=amount)


def test_a_payment_settles_only_its_clients_issued_invoices(world: World) -> None:
    client, view = issued(world)
    body = {"company_id": str(world.company_id), "currency": "EGP", "amount_minor": 500, "received_on": str(today()),
            "reference": "R", "allocations": [{"invoice_id": view["id"], "amount_minor": 500}]}  # fmt: skip
    assert codes(send(client, "POST", "/api/v1/payments", body)) == ["invoice_not_payable"]
    assert codes(pay(client, {**view, "id": str(world.invoice_id)}, 500, 500)) == ["invoice_not_payable"]  # a draft
    late = {**body, "allocations": [], "received_on": str(today() + timedelta(days=9))}
    assert codes(send(client, "POST", "/api/v1/payments", late)) == ["invalid_date"]


def test_L_14_payments_at_the_same_moment_never_exceed_the_balance() -> None:
    with committed_orgs() as orgs:
        made: list[World] = []

        def prepare() -> None:
            world = build_world("Race")
            orgs.append(world.organization_id)
            made.append(world)
            connections.close_all()

        setup = threading.Thread(target=prepare)
        setup.start()
        setup.join()
        world, outcomes = made[0], []  # its issued invoice owes 50.00

        def work(i: int) -> None:
            try:
                with as_owner(world) as actor:
                    view = invoices.get_invoice(actor, world.issued_invoice_id)
                    payments.record(actor, {
                        "company_id": view.company_id, "currency": "EGP", "amount_minor": 2_000, "method": "cash",
                        "received_on": today(), "reference": f"R{i}",
                        "allocations": [{"invoice_id": view.id, "amount_minor": 2_000}],
                    })  # fmt: skip
                outcomes.append("paid")
            except Problem as problem:
                outcomes.append(problem.errors[0]["code"])
            finally:
                connections["default"].close()

        threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert sorted(outcomes) == ["above_balance"] * 6 + ["paid"] * 2


def test_N_9_a_credit_note_never_exceeds_what_is_owed(world: World) -> None:
    client, view = issued(world)
    line = view["lines"][0]["id"]
    pay(client, view, 910_000, 910_000)  # 8,000.00 remain
    refused = credit(client, view, lines=[{"line_id": line, "amount_minor": 900_000}])
    assert (codes(refused), refused.json()["rule"]) == (["above_remaining"], "N-9")
    assert codes(credit(client, view)) == ["above_remaining"]  # the whole invoice, partly paid
    staff, _ = person(world, "finance_staff")
    assert problem_code(credit(staff, view)) == "policy.forbidden"  # SOD-5: a finance manager corrects
    done = credit(client, view, lines=[{"line_id": line, "amount_minor": 114_000}])
    assert done.status_code == 201, done.content
    body = done.json()
    note = body["credit_notes"][0]
    assert (body["credited_minor"], body["owed_minor"]) == (114_000, 686_000)
    text = pdf_text(client.get(f"/api/v1/credit-notes/{note['id']}/pdf").content)
    assert "Credit note" in text
    assert "1,140.00 EGP" in text
    assert "1,000.00 EGP" in text  # before tax
    with tenant_context(world.organization_id):
        for change in (lambda: CreditNote.objects.filter(id=note["id"]).update(reason="x"),
                       lambda: CreditNote.objects.filter(id=note["id"]).delete()):  # fmt: skip
            with pytest.raises(Error), transaction.atomic():
                change()
        with pytest.raises(Error, match="N-9"), transaction.atomic():
            CreditNote.objects.create(
                number="X", invoice_id=view["id"], issue_date=today(), reason="x", net_minor=700_000, tax_minor=0,
                total_minor=700_000, base_total_minor=0, created_by_id=world.owner_membership_id,
            )  # fmt: skip


def test_N_9_a_whole_invoice_can_be_credited_to_bill_its_work_again(world: World) -> None:
    client, view = issued(world)
    line = view["lines"][0]["id"]
    partly = credit(client, view, lines=[{"line_id": line, "amount_minor": 100}], bill_again=True)
    assert codes(partly) == ["whole_invoice_only"]
    assert run(client, world)["proposals"] == []
    done = credit(client, view, bill_again=True).json()
    assert (done["owed_minor"], done["can_credit"]) == (0, False)
    [again] = run(client, world)["proposals"]
    assert again["total_minor"] == view["total_minor"]
    assert run(client, world)["proposals"] == []


def test_FR_FIN_06_what_clients_owe_by_how_late_it_is(world: World) -> None:
    client, view = issued(world)
    pay(client, view, 20_000)  # credit
    [row] = client.get("/api/v1/receivables").json()
    # the world's other invoice still owes 50.00
    assert (row["buckets_minor"], row["owed_minor"], row["credit_minor"]) == (
        [1_715_000, 0, 0, 0, 0],
        1_715_000,
        20_000,
    )
    for status, expected in (("unpaid", 2), ("late", 0), ("paid", 0)):
        assert len(client.get(f"/api/v1/invoices?filter[status]={status}").json()) == expected, status
    pay(client, view, 1_710_000, 1_710_000)
    assert [i["id"] for i in client.get("/api/v1/invoices?filter[status]=paid").json()] == [view["id"]]


def test_FR_FIN_06_a_reminder_names_what_is_still_owed(world: World) -> None:
    client, view = issued(world)
    pay(client, view, 10_000, 10_000)
    path, body = f"/api/v1/invoices/{view['id']}/send", {"email": "ap@client.example", "reminder": True}
    sent = send(client, "POST", path, body, f'"{view["version"]}"')
    assert sent.status_code == 200
    assert "17,000.00 EGP" in str(mail.outbox[-1].body)
    pay(client, view, 1_700_000, 1_700_000)
    assert problem_code(send(client, "POST", path, body, f'"{sent.json()["version"]}"')) == "state.invalid_transition"


def test_account_managers_see_the_payments_of_their_clients(world: World) -> None:
    account, account_id = person(world, "account_manager")
    assert account.get("/api/v1/payments").json() == account.get("/api/v1/receivables").json() == []
    with tenant_context(world.organization_id):
        company = Invoice.objects.get(id=world.issued_invoice_id).company
        company.account_manager_id = account_id
        company.save()
    [payment] = account.get("/api/v1/payments").json()
    assert (payment["id"], payment["can_manage"]) == (str(world.payment_id), False)
    assert account.get("/api/v1/receivables").json()[0]["owed_minor"] == 5_000
    assert problem_code(pay(account, {"company_id": payment["company_id"]}, 5)) == "policy.forbidden"
