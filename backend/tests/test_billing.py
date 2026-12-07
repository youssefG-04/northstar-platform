"""S1.7a: invoice runs and invoices. Rules L-13 (issued invoices never change), SOD-5 (a second person above the
threshold), N-1 (retainer overage), N-5 (gap-free numbers), N-6 (line taxes add up), N-7 (exchange rate at issue), and
FR-FIN-02: nothing is billed twice and every line names its source.

The world (tests/support.py): an approved fixed agreement of 1,710,000 including 14% VAT, all due on 31 Jan 2027, with a
billable project on which the team member has 90 unapproved minutes today."""

import re
import threading
import time
import uuid
from copy import copy
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pypdfium2 as pdfium
import pytest
from django.core import mail
from django.db import Error, connection, connections, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext

from contexts.billing.domain.lines import LineError, before_tax, hours, including_tax, share
from contexts.billing.domain.periods import Period, periods
from contexts.billing.domain.retainers import usage
from contexts.billing.models import Invoice, InvoiceLine
from contexts.commercial.application import agreements
from contexts.commercial.domain.retainer import rollover
from contexts.commercial.models import Agreement, AgreementLine, AgreementVersion, BillingItem, ChangeOrder
from contexts.finance.application import setup as finance
from contexts.finance.domain.fx import convert
from contexts.resourcing.models import TimeEntry, Timesheet
from kernel import clock
from kernel.problems import Problem
from kernel.tenancy import tenant_context
from tests.support import World, build_world, committed_orgs, insert_committed_org, problem_code, raw_connect
from tests.test_delivery import as_owner, client_of, owner, person, send

pytestmark = pytest.mark.django_db


@pytest.fixture
def world() -> World:
    return build_world("Billing")


def today() -> date:
    return clock.now().date()


def run(client: Client, world: World, through: date | None = None, **scope: Any) -> Any:
    body = {"legal_entity_id": str(world.legal_entity_id), "through": str(through or today() + timedelta(days=90))}
    response = send(client, "POST", "/api/v1/invoice-runs", {**body, **scope})
    assert response.status_code == 201, response.content
    return response.json()


def invoice(client: Client, key: str) -> Any:
    response = client.get(f"/api/v1/invoices/{key}")
    assert response.status_code == 200, response.content
    return response.json()


def issue(client: Client, key: str, version: int, *, idempotency_key: str = "") -> Any:
    headers = {"If-Match": f'"{version}"', "Idempotency-Key": idempotency_key or uuid.uuid4().hex}
    return client.post(f"/api/v1/invoices/{key}/issue", "{}", content_type="application/json", headers=headers)


def drafted(world: World) -> tuple[Client, Any]:
    """The Owner's draft for the whole fixed fee."""
    client = owner(world)
    proposals = run(client, world)["proposals"]
    assert len(proposals) == 1
    return client, invoice(client, proposals[0]["id"])


def keep(line: dict[str, Any], **changes: Any) -> dict[str, Any]:
    names = ("id", "description_en", "description_ar", "tax_code_id", "quantity", "unit_price_minor", "unit", "reason")
    return {**{n: line[n] for n in names}, **changes}


# pure rules -------------------------------------------------------------------------------------------------------


def test_N_6_line_taxes_round_per_line_and_agreed_totals_are_kept() -> None:
    assert before_tax(Decimal("1.5"), 333, 1400) == before_tax(Decimal("1.50000"), 333, 1400)
    third = before_tax(hours(20), 100_000, 1400)
    assert (third.net_minor, third.tax_minor, third.total_minor) == (33_333, 4_667, 38_000)
    for total in (1, 99, 100, 101, 1_710_000, 999_999_999):
        split = including_tax(total, 1400)
        assert split.net_minor + split.tax_minor == split.total_minor == total
        assert abs(split.tax_minor * 10_000 - split.net_minor * 1400) <= 10_000  # within one minor unit
    for amount, weights in ((100, [1, 1, 1]), (7, [5, 3]), (0, [1, 2]), (5, [0, 0])):
        assert sum(share(amount, weights)) == amount
    for quantity, price, code in (("0", 1, "invalid_quantity"), ("0.000001", 1, "invalid_quantity"),
                                  ("1", -1, "invalid_price")):  # fmt: skip
        with pytest.raises(LineError, match=code):
            before_tax(Decimal(quantity), price, 0)


def test_N_7_conversion_respects_each_currencys_minor_digits() -> None:
    assert convert(100_00, "USD", "EGP", Decimal("48.5")) == 485_000
    assert convert(1_000, "KWD", "EGP", Decimal("158.123456")) == 15_812  # 1.000 KWD
    assert convert(500, "JPY", "EGP", Decimal("0.31")) == 15_500


def test_retainer_periods_follow_the_agreements_start_and_its_last_days() -> None:
    rows = list(periods(date(2027, 1, 31), date(2027, 4, 14), date(2027, 12, 31)))
    assert [(p.start, p.end) for p in rows] == [
        (date(2027, 1, 31), date(2027, 2, 27)), (date(2027, 2, 28), date(2027, 3, 30)),
        (date(2027, 3, 31), date(2027, 4, 14)),
    ]  # fmt: skip
    assert [p.portion for p in rows] == [1, 1, Decimal("0.5")]
    assert len(list(periods(date(2027, 1, 1), None, date(2027, 3, 1)))) == 3  # a period is due when it begins


def test_N_1_N_2_unused_hours_roll_over_before_anything_is_over_the_allowance() -> None:
    rows = list(periods(date(2027, 1, 1), None, date(2027, 3, 31)))
    spent = {1: Decimal(4), 2: Decimal(13), 3: Decimal(12)}

    def used(p: Period) -> Decimal:
        return spent[p.start.month]

    found = list(usage(rows, lambda p: Decimal(10), used, lambda unused: rollover(unused, "cap", Decimal(4))))
    assert [(int(u.available), int(u.over)) for u in found] == [(10, 0), (14, 0), (11, 1)]


# invoice runs (FR-FIN-02) -----------------------------------------------------------------------------------------


def test_FR_FIN_02_a_run_bills_what_is_due_once(world: World) -> None:
    client = owner(world)
    assert run(client, world, today() - timedelta(days=360))["proposals"] == []  # nothing due yet
    first = run(client, world)
    [row] = first["proposals"]
    assert (row["total_minor"], row["issues"], row["agreement_id"]) == (1_710_000, [], str(world.agreement_id))
    view = invoice(client, row["id"])
    [line] = view["lines"]
    assert (line["kind"], line["net_minor"], line["tax_minor"], line["tax_bp"]) == (
        "schedule", 1_500_000, 210_000, 1400,
    )  # fmt: skip
    assert run(client, world)["proposals"] == []  # billed once
    dropped = send(client, "POST", f"/api/v1/invoices/{row['id']}/void-draft", {}, f'"{view["version"]}"')
    assert dropped.json()["status"] == "void"
    assert len(run(client, world)["proposals"]) == 1  # the discarded draft's work is due again


def copy_agreements(world: World, count: int) -> None:
    """More agreements like the world's, each with one instalment to bill."""
    with tenant_context(world.organization_id):
        agreement = Agreement.objects.get(id=world.agreement_id)
        version = agreement.versions.get(number=agreement.current_version)
        line = version.lines.get()
        made = []
        for n in range(count):
            agreement.pk, agreement.number, agreement.proposal_id, agreement.opportunity_id = None, f"C-{n}", None, None
            version.pk, line.pk = None, None
            agreement.id, version.id, line.id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            agreement._state.adding = version._state.adding = line._state.adding = True
            version.agreement_id, line.version_id = agreement.id, version.id
            made.append((copy(agreement), copy(version), copy(line)))
        Agreement.objects.bulk_create([a for a, _, _ in made])
        AgreementVersion.objects.bulk_create([v for _, v, _ in made])
        AgreementLine.objects.bulk_create([li for _, _, li in made])
        BillingItem.objects.bulk_create(
            [BillingItem(version=v, due_date=today(), description="Fee", amount_minor=11_400) for _, v, _ in made]
        )


def test_NFR_a_run_of_200_agreements_is_quick(world: World) -> None:
    client = owner(world)
    copy_agreements(world, 200)
    started = time.perf_counter()
    with CaptureQueriesContext(connection) as queries:
        found = run(client, world)
    assert len(found["proposals"]) == 201
    assert time.perf_counter() - started < 60  # the target of S1.7; it takes under a second
    assert len(queries) < 300, len(queries)  # about one per agreement: marking what it billed


def test_FR_FIN_02_a_line_taken_off_a_draft_is_due_again(world: World) -> None:
    client, view = drafted(world)
    manual = {"description_en": "Printing", "reason": "Asked for by phone", "quantity": "2", "unit_price_minor": 5_000,
              "tax_code_id": str(world.tax_code_id)}  # fmt: skip
    path = f"/api/v1/invoices/{view['id']}"
    without = send(client, "PATCH", path, {"lines": [manual]}, f'"{view["version"]}"').json()
    assert (without["net_minor"], without["tax_minor"], without["total_minor"]) == (10_000, 1_400, 11_400)
    assert [p["total_minor"] for p in run(client, world)["proposals"]] == [1_710_000]
    bare = send(client, "PATCH", path, {"lines": [{**manual, "reason": ""}]}, f'"{without["version"]}"')
    assert bare.json()["errors"] == [{"field": "lines[0].reason", "code": "required"}]


def test_a_change_order_never_makes_billed_work_due_again(world: World) -> None:
    """New agreement versions copy the schedule; an item already billed stays billed, and the change is billed with
    its tax."""
    client, _ = drafted(world)
    apply_change(world, "2")
    [row] = run(client, world, today() + timedelta(days=90))["proposals"]
    assert row["total_minor"] == 342_000  # 2 hours at 1,500.00 and 14% VAT


def apply_change(world: World, quantity: str) -> None:
    with as_owner(world) as actor, tenant_context(world.organization_id):
        co = agreements.create_change_order(actor, world.agreement_id, title="Scope", reason="")
        line = {"service_id": str(world.service_id), "quantity_delta": quantity, "tax_code_id": str(world.tax_code_id)}
        co = agreements.set_change_lines(actor, co.id, [line], billing_date=today(), lock=co.lock)
        row = ChangeOrder.objects.get(id=co.id)
        row.status = "client_approved"
        row.save()
        agreements.apply_change_order(actor, co.id, lock=row.version_lock)


def test_a_smaller_scope_shortens_the_schedule_unless_it_was_invoiced(world: World) -> None:
    apply_change(world, "-4")
    client = owner(world)
    [row] = run(client, world)["proposals"]
    assert row["total_minor"] == 1_026_000  # 6 hours
    with pytest.raises(Problem) as caught:
        apply_change(world, "-1")
    assert caught.value.errors == [{"field": "lines", "code": "already_invoiced"}]


def approve_time(world: World, **values: Any) -> None:
    """Approve the team member's week and price its time."""
    Timesheet.objects.filter(id=world.timesheet_id).update(status="approved")
    TimeEntry.objects.filter(timesheet_id=world.timesheet_id).update(billable=True, **values)


def test_time_and_materials_bill_approved_time_at_its_own_rate(world: World) -> None:
    client = owner(world)
    with tenant_context(world.organization_id):
        Agreement.objects.filter(id=world.agreement_id).update(kind="tm")
        BillingItem.objects.update(amount_minor=0)
        TimeEntry.objects.update(billable=True)
    waiting = run(client, world)
    assert waiting["proposals"] == []
    assert [(e["code"], e["minutes"]) for e in waiting["exceptions"]] == [("unapproved_time", 90)]
    with tenant_context(world.organization_id):
        approve_time(world, sell_currency="USD", sell_minor_per_hour=100)
    assert [(e["code"], e["currency"]) for e in run(client, world)["exceptions"]] == [("currency_mismatch", "USD")]
    with tenant_context(world.organization_id):
        approve_time(world, sell_currency="EGP", sell_minor_per_hour=80_000)
    [row] = run(client, world)["proposals"]
    [line] = invoice(client, row["id"])["lines"]
    assert (line["kind"], line["quantity"], line["unit_price_minor"], line["net_minor"]) == (
        "time",
        "1.5",
        80_000,
        120_000,
    )
    assert line["project_id"] == str(world.project_id)
    assert run(client, world)["proposals"] == []
    # Invoiced time keeps its hours: the week cannot be reopened until the draft is gone.
    sheet = f"/api/v1/timesheets/{world.timesheet_id}"
    reopen = send(client, "POST", f"{sheet}/reopen", {"reason": "Wrong task"}, client.get(sheet)["ETag"])
    assert reopen.json()["errors"] == [{"field": "reason", "code": "time_invoiced"}]
    version = invoice(client, row["id"])["version"]
    assert send(client, "POST", f"/api/v1/invoices/{row['id']}/void-draft", {}, f'"{version}"').status_code == 200
    again = send(client, "POST", f"{sheet}/reopen", {"reason": "Wrong task"}, client.get(sheet)["ETag"])
    assert again.status_code == 200


def retainer(world: World, *, overage: int | None) -> None:
    """The agreement as a retainer of 1 hour a month since two months ago, with 90 minutes worked in the first."""
    start = today() - timedelta(days=45)
    Agreement.objects.filter(id=world.agreement_id).update(kind="retainer")
    BillingItem.objects.update(amount_minor=0)
    AgreementVersion.objects.filter(agreement_id=world.agreement_id).update(
        start_date=start, end_date=None, retainer_fee_minor=500_000, overage_rate_minor=overage,
    )  # fmt: skip
    AgreementLine.objects.filter(version__agreement_id=world.agreement_id).update(allowance=True, quantity=1)
    approve_time(world, date=start + timedelta(days=3))


def test_N_1_overage_is_billed_only_under_the_agreements_terms(world: World) -> None:
    client = owner(world)
    with tenant_context(world.organization_id):
        retainer(world, overage=None)
    found = run(client, world, today())
    view = invoice(client, found["proposals"][0]["id"])
    assert [(li["kind"], li["net_minor"]) for li in view["lines"]] == [("retainer", 500_000)] * 2
    assert [(e["code"], e["minutes"]) for e in found["exceptions"]] == [("overage_without_terms", 30)]
    with tenant_context(world.organization_id):
        AgreementVersion.objects.filter(agreement_id=world.agreement_id).update(overage_rate_minor=90_000)
    [row] = run(client, world, today())["proposals"]
    [line] = invoice(client, row["id"])["lines"]
    assert (line["kind"], line["quantity"], line["net_minor"]) == ("overage", "0.5", 45_000)
    assert run(client, world, today())["proposals"] == []


# issuing ----------------------------------------------------------------------------------------------------------


def test_L_13_an_issued_invoice_never_changes(world: World) -> None:
    client, view = drafted(world)
    key = uuid.uuid4().hex
    issued = issue(client, view["id"], view["version"], idempotency_key=key)
    assert issued.status_code == 200, issued.content
    body = issued.json()
    assert re.fullmatch(r"NA-INV-\d{4}-0002", body["number"])
    assert date.fromisoformat(body["due_date"]) == date.fromisoformat(body["issue_date"]) + timedelta(days=30)
    assert issue(client, view["id"], view["version"], idempotency_key=key).json() == body  # repeated safely
    assert problem_code(issue(client, view["id"], body["version"])) == "state.invalid_transition"
    path, version = f"/api/v1/invoices/{view['id']}", f'"{body["version"]}"'
    for refused in (
        send(client, "PATCH", path, {"lines": []}, version),
        send(client, "POST", f"{path}/void-draft", {}, version),
    ):
        assert (refused.status_code, problem_code(refused)) == (409, "state.invalid_transition")
        assert refused.json()["rule"] == "L-13"
    # The database refuses too, whatever the application does.
    with tenant_context(world.organization_id):
        for change in (
            lambda: Invoice.objects.filter(id=view["id"]).update(total_minor=1, net_minor=1, tax_minor=0),
            lambda: Invoice.objects.filter(id=view["id"]).update(status="draft", number=""),
            lambda: InvoiceLine.objects.filter(invoice_id=view["id"]).update(description_en="Other"),
            lambda: InvoiceLine.objects.filter(invoice_id=view["id"]).delete(),
            lambda: Invoice.objects.filter(id=view["id"]).delete(),
        ):
            with pytest.raises(Error), transaction.atomic():
                change()


def test_N_6_issuing_needs_a_tax_code_on_every_line_and_fixes_the_rates(world: World) -> None:
    client, view = drafted(world)
    path = f"/api/v1/invoices/{view['id']}"
    line = keep(view["lines"][0], tax_code_id=None, unit_price_minor=1, quantity="9")
    body = send(client, "PATCH", path, {"lines": [line]}, f'"{view["version"]}"').json()
    assert (body["total_minor"], body["issues"]) == (1_710_000, ["missing_tax_code"])  # its price stays as agreed
    refused = issue(client, view["id"], body["version"])
    assert refused.json()["errors"] == [{"field": "lines[0].tax_code_id", "code": "required"}]
    extra = {"description_en": "Courier", "reason": "Delivery", "unit_price_minor": 3_333,
             "tax_code_id": str(world.tax_code_id)}  # fmt: skip
    line["tax_code_id"] = str(world.tax_code_id)
    body = send(client, "PATCH", path, {"lines": [line, extra]}, f'"{body["version"]}"').json()
    issued = issue(client, view["id"], body["version"]).json()
    assert issued["tax_minor"] == sum(li["tax_minor"] for li in issued["lines"]) == 210_000 + 467
    assert issued["total_minor"] == issued["net_minor"] + issued["tax_minor"]


def test_N_7_the_exchange_rate_is_kept_with_the_invoice(world: World) -> None:
    with tenant_context(world.organization_id):
        Agreement.objects.filter(id=world.agreement_id).update(currency="USD")
    client, view = drafted(world)
    assert view["issues"] == ["no_fx_rate"]
    refused = issue(client, view["id"], view["version"])
    assert refused.json()["errors"] == [{"field": "currency", "code": "no_fx_rate"}]

    def rate(value: str, day: date) -> None:
        response = send(client, "POST", "/api/v1/finance/fx-rates", {
            "currency": "usd", "base_currency": "EGP", "rate": value, "date": str(day), "source": "CBE",
        })  # fmt: skip
        assert response.status_code == 201, response.content

    rate("48.5", today() - timedelta(days=2))
    rate("60", today() + timedelta(days=3))  # later rates do not count
    issued = issue(client, view["id"], view["version"]).json()
    assert (issued["currency"], issued["total_minor"]) == ("USD", 1_710_000)
    kept = (issued["fx_rate"], issued["fx_source"], issued["fx_date"], issued["base_total_minor"])
    assert kept == ("48.5", "CBE", str(today() - timedelta(days=2)), 82_935_000)
    rate("55", today())
    again = invoice(client, view["id"])
    assert (again["fx_rate"], again["base_total_minor"]) == ("48.5", 82_935_000)


def test_SOD_5_a_large_invoice_needs_a_second_person(world: World) -> None:
    client, view = drafted(world)
    settings = send(client, "PUT", "/api/v1/invoices/settings", {"approval_threshold_minor": 1_000_000})
    assert settings.status_code == 200
    alone = issue(client, view["id"], view["version"])
    assert (alone.status_code, problem_code(alone), alone.json()["rule"]) == (403, "policy.sod_violation", "SOD-5")
    path = f"/api/v1/invoices/{view['id']}"
    asked = send(client, "POST", f"{path}/request-approval", {}, f'"{view["version"]}"').json()
    other = client_of(world, world.co_owner_membership_id)
    decide = f"/api/v1/approvals/{asked['approval_id']}/decide"
    own = send(client, "POST", decide, {"decision": "approve"})
    assert problem_code(own) == "policy.sod_violation"
    assert send(other, "POST", decide, {"decision": "approve"}).status_code == 200
    approved = invoice(client, view["id"])
    assert approved["approved_by_name"]
    # Changing the amounts afterwards needs a new approval.
    changed = send(client, "PATCH", path, {"lines": [keep(view["lines"][0])]}, f'"{approved["version"]}"').json()
    assert problem_code(issue(client, view["id"], changed["version"])) == "policy.sod_violation"
    assert issue(other, view["id"], changed["version"]).status_code == 200  # the second person issues it


def test_N_5_numbers_have_no_gaps_when_many_invoices_are_issued_at_once() -> None:
    with committed_orgs() as orgs:
        entity = uuid.uuid4()
        with raw_connect("owner") as conn, conn.cursor() as cur:
            org = insert_committed_org(cur, "Numbers")
            orgs.append(org)
            cur.execute("SELECT set_config('app.org_id', %s, false)", (str(org),))
            cur.execute(
                "INSERT INTO finance_legalentity (id, organization_id, name_en, name_ar, country, base_currency, "
                "tax_registration, address, prefix, is_default, created_at) "
                "VALUES (%s, %s, 'N', '', 'EG', 'EGP', '', '', 'N', true, now())", (entity, org),
            )  # fmt: skip
        numbers: list[str] = []

        def work(i: int) -> None:
            try:
                with tenant_context(org):
                    number = finance.next_number(entity, "INV", date(2027, 1, 1))
                    if i % 5 == 0:
                        raise ValueError("this invoice fails after taking its number")
                numbers.append(number)
            except ValueError:
                pass
            finally:
                connections["default"].close()  # back to the pool, as at the end of a request

        threads = [threading.Thread(target=work, args=(i,)) for i in range(60)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert sorted(numbers) == [f"N-INV-2027-{n:04d}" for n in range(1, 49)]


# documents and access ---------------------------------------------------------------------------------------------


def pdf_text(body: bytes) -> str:
    document = pdfium.PdfDocument(body)
    return "\n".join(document[i].get_textpage().get_text_range() for i in range(len(document)))


def test_the_client_opens_the_invoice_from_the_email_in_either_language(world: World) -> None:
    client, view = drafted(world)
    path = f"/api/v1/invoices/{view['id']}"
    early = send(client, "POST", f"{path}/send", {"email": "ap@client.example"}, f'"{view["version"]}"')
    assert problem_code(early) == "state.invalid_transition"
    assert "Draft invoice" in pdf_text(client.get(f"{path}/pdf").content)
    issued = issue(client, view["id"], view["version"]).json()
    sent = send(client, "POST", f"{path}/send", {"email": "ap@client.example", "language": "ar"},
                f'"{issued["version"]}"')  # fmt: skip
    assert (sent.status_code, sent.json()["sent_to"]) == (200, "ap@client.example")
    link = re.search(r"/api/v1/public/invoices/\S+", str(mail.outbox[-1].body))
    assert link
    body = Client().get(link.group(0))
    assert (body.status_code, body["Content-Type"]) == (200, "application/pdf")
    text = pdf_text(body.content)
    assert issued["number"] in text
    assert "فاتورة ضريبية" in text
    english = client.get(f"{path}/pdf?lang=en").content
    assert "Tax invoice" in pdf_text(english)
    assert "17,100.00 EGP" in pdf_text(english)
    assert client.get(f"{path}/pdf?lang=en").content == english  # kept as first produced
    token = link.group(0).split("/")[-1].split("?")[0]
    assert Client().get(f"/api/v1/public/invoices/{token[:-2]}xx").status_code == 404
    with tenant_context(world.organization_id):
        Invoice.objects.filter(id=view["id"]).update(link_expires_at=clock.now())
    assert Client().get(link.group(0)).status_code == 404


def test_finance_staff_draft_managers_issue_and_account_managers_read_their_clients(world: World) -> None:
    client, view = drafted(world)
    staff, _ = person(world, "finance_staff")
    assert invoice(staff, view["id"])["can_edit"] is True
    assert problem_code(issue(staff, view["id"], view["version"])) == "policy.forbidden"
    account, account_id = person(world, "account_manager")
    assert account.get("/api/v1/invoices").json() == []
    assert account.get(f"/api/v1/invoices/{view['id']}").status_code == 404
    with tenant_context(world.organization_id):
        company = Invoice.objects.get(id=view["id"]).company
        company.account_manager_id = account_id
        company.save()
    seen = invoice(account, view["id"])
    assert (seen["can_edit"], seen["can_issue"]) == (False, False)
    assert client.get(f"/api/v1/invoices/{uuid.uuid4()}").status_code == 404
