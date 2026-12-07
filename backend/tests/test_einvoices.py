"""S1.8: registering invoices and credit notes with the Egyptian Tax Authority (FR-FIN-04; N-8)."""

import random
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar

import pytest
from django.db import Error, transaction
from django.test import Client

from contexts.billing.domain import eta
from contexts.billing.infrastructure.einvoicing import Outcome
from contexts.billing.models import EInvoice
from contexts.billing.tasks import submit_einvoice
from contexts.crm.models import Company
from kernel.tenancy import tenant_context
from tests.support import World, build_world, problem_code
from tests.test_billing import drafted, issue
from tests.test_delivery import owner, send

ADDRESS = {"governorate": "Cairo", "city": "Maadi", "street": "Road 9", "building": "12"}
UUID = "TZRKK8MFZCPSTW9XCYWBMKME11"


def faults(document: Mapping[str, Any]) -> list[str]:
    """The equations the authority publishes (https://sdk.invoicing.eta.gov.eg/document-validation-rules/)."""

    def d(value: Any) -> Decimal:
        return Decimal(str(value))

    out = []
    lines = document["invoiceLines"]
    for n, line in enumerate(lines):
        value, [vat] = line["unitValue"], line["taxableItems"]
        if value["currencySold"] != "EGP":
            egp = d(value["amountSold"]) * d(value["currencyExchangeRate"])
            if eta._five(egp) != d(value["amountEGP"]):
                out.append(f"line {n}: amountEGP")
        if d(line["salesTotal"]) != eta._five(d(line["quantity"]) * d(value["amountEGP"])):
            out.append(f"line {n}: salesTotal")
        if d(vat["amount"]) != eta._five(d(line["netTotal"]) * d(vat["rate"]) / 100):
            out.append(f"line {n}: VAT")
        if d(line["total"]) != d(line["netTotal"]) + d(vat["amount"]):
            out.append(f"line {n}: total")
    if d(document["totalSalesAmount"]) != sum(d(line["salesTotal"]) for line in lines):
        out.append("totalSalesAmount")
    if d(document["taxTotals"][0]["amount"]) != sum(d(line["taxableItems"][0]["amount"]) for line in lines):
        out.append("taxTotals")
    if d(document["totalAmount"]) != sum(d(line["total"]) for line in lines):
        out.append("totalAmount")
    for party in ("issuer", "receiver"):
        if not all((document[party]["id"], document[party]["name"], *document[party]["address"].values())):
            out.append(party)
    return out


class Authority:
    """A provider that answers as the authority documents it."""

    answers: ClassVar[list[Outcome]] = []
    submitted: ClassVar[list[str]] = []

    def submit(self, key: str, document: Mapping[str, Any]) -> Outcome:
        self.submitted.append(key)
        found = faults(document)
        return Outcome("rejected", errors=found) if found else Outcome("sent", reference=key)

    def status(self, reference: str) -> Outcome:
        return self.answers.pop(0)


def test_documents_pass_the_authoritys_equations() -> None:
    """The acceptance criterion is 98% in the provider's sandbox. Of the published equations, none may fail."""
    home = eta.Address("EG", "Cairo", "Maadi", "Road 9", "12")
    rng = random.Random(8)  # noqa: S311 - repeatable samples
    for n in range(500):
        currency, rate = rng.choice([("EGP", Decimal(1)), ("USD", Decimal("48.51234567"))])
        items = []
        for _ in range(rng.randint(1, 8)):
            quantity, price = Decimal(rng.randint(1, 50_000)) / 100, Decimal(rng.randint(100, 5_000_000)) / 100
            net = max((quantity * price).quantize(Decimal("0.01")), Decimal("0.01"))
            unit, tax_bp = rng.choice(["hour", "day", "item"]), rng.choice([0, 500, 1400])
            items.append(eta.Item("Work", unit, quantity, price, net, tax_bp))
        document = eta.build(
            kind="i", number=f"NI-INV-2026-{n:04}", issued_at=datetime(2026, 11, 1, 9, tzinfo=UTC), activity="7310",
            item_code="EG-1-1", seller=eta.Party("B", "123-456-789", "Nile", home, "0"),
            buyer=eta.Party("B", "987 654 321", "Foods", home), currency=currency, rate=rate, items=items,
        )  # fmt: skip
        assert faults(document) == []
        assert document["issuer"]["id"] == "123456789"


@pytest.fixture
def world(db: None) -> World:
    return build_world("Registered")


def register(client: Client, world: World) -> dict[str, Any]:
    """E-invoicing on, and an issued invoice."""
    entity = next(
        e for e in client.get("/api/v1/finance/legal-entities").json() if e["id"] == str(world.legal_entity_id)
    )
    body = {k: entity[k] for k in ("name_en", "name_ar", "country", "base_currency", "address", "prefix")}
    send(client, "PATCH", f"/api/v1/finance/legal-entities/{entity['id']}", {**body, "tax_registration": "123-456-789"})
    profile = {"activity_code": "7310", "item_code": "EG-1-1", **ADDRESS}
    saved = send(client, "PUT", f"/api/v1/finance/e-invoicing/{entity['id']}", profile)
    assert saved.status_code == 200, saved.json()
    _, view = drafted(world)
    assert view["issues"] == ["no_client_details"]
    assert issue(client, view["id"], view["version"]).json()["errors"][0]["code"] == "no_client_details"
    assert send(client, "PUT", f"/api/v1/invoices/{view['id']}/client-tax-details", ADDRESS).status_code == 200
    with tenant_context(world.organization_id):
        Company.objects.filter(id=view["company_id"]).update(tax_id="987-654-321")
    done = issue(client, view["id"], view["version"])
    assert done.status_code == 200, done.json()
    return dict(done.json())


def submissions(client: Client, view: dict[str, Any]) -> list[dict[str, Any]]:
    return list(client.get(f"/api/v1/invoices/{view['id']}/e-invoices").json()["submissions"])


def mail(client: Client, view: dict[str, Any]) -> Any:
    version = client.get(f"/api/v1/invoices/{view['id']}").json()["version"]
    return send(client, "POST", f"/api/v1/invoices/{view['id']}/send", {"email": "ap@client.example"}, f'"{version}"')


def test_N_8_a_rejected_invoice_is_never_final(world: World) -> None:
    client = owner(world)
    view = register(client, world)
    assert view["einvoice"] == "waiting"
    assert mail(client, view).json()["rule"] == "N-8"
    [first] = submissions(client, view)
    document = client.get(f"/api/v1/e-invoices/{first['id']}/document").json()
    assert (document["internalID"], faults(document)) == (view["number"], [])
    path = f"/api/v1/e-invoices/{first['id']}"
    assert send(client, "POST", f"{path}/answer", {"authority_id": "nope"}).status_code == 422
    assert send(client, "POST", f"{path}/answer", {"errors": "Unknown buyer"}).status_code == 200
    assert mail(client, view).json()["rule"] == "N-8"
    assert problem_code(send(client, "POST", f"{path}/answer", {"authority_id": UUID})) == "state.invalid_transition"
    with tenant_context(world.organization_id), pytest.raises(Error, match="N-8"), transaction.atomic():
        EInvoice.objects.filter(id=first["id"]).update(status="accepted", authority_id=UUID)
    # Submitting again is one new submission, however often it is asked for.
    for _ in range(2):
        assert send(client, "POST", f"{path}/retry").status_code == 200
    second, _ = submissions(client, view)
    send(client, "POST", f"/api/v1/e-invoices/{second['id']}/answer", {"authority_id": UUID})
    assert client.get(f"/api/v1/invoices/{view['id']}").json()["einvoice"] == "accepted"
    assert mail(client, view).status_code == 200


def test_the_provider_submits_once_and_takes_the_credit_notes_too(world: World, settings: Any) -> None:
    settings.NS_EINVOICE_PROVIDER = f"{__name__}.Authority"
    Authority.submitted = []
    Authority.answers = [Outcome("sent"), Outcome("accepted", authority_id=UUID)]
    client = owner(world)
    view = register(client, world)
    part = [{"line_id": view["lines"][0]["id"], "amount_minor": 100}]
    body = {"reason": "Agreed", "lines": part}
    path = f"/api/v1/invoices/{view['id']}/credit-notes"
    assert send(client, "POST", path, body, f'"{view["version"]}"').status_code == 201
    [first] = submissions(client, view)  # the credit note waits for its invoice
    assert first["can_record"] is False
    with tenant_context(world.organization_id):
        from contexts.billing.application import einvoices

        for status in ("sent", "sent", "accepted", "accepted"):
            assert einvoices.submit(uuid.UUID(first["id"])) == status
    assert Authority.submitted == [first["id"]]
    credit = next(s for s in submissions(client, view) if s["id"] != first["id"])
    document = client.get(f"/api/v1/e-invoices/{credit['id']}/document").json()
    assert (document["documentType"], document["references"], faults(document)) == ("c", [UUID], [])
    assert submit_einvoice.name == "einvoice.submit"
