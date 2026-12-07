"""S1.7c: expenses, their receipts and approval (SOD-1), and billing the client once (N-10)."""

import uuid
from typing import Any

import pytest
from django.db import Error, transaction
from django.test import Client

from contexts.expenses.models import Expense
from contexts.files.models import File
from kernel.tenancy import tenant_context
from tests.support import World, build_world, problem_code
from tests.test_billing import invoice, issue, run, today
from tests.test_delivery import lead, member, owner, person, send

pytestmark = pytest.mark.django_db


@pytest.fixture
def world() -> World:
    return build_world("Expenses")


def spend(client: Client, world: World, **extra: Any) -> Any:
    body = {"category": "travel", "description": "Taxi to the shoot", "spent_on": today().isoformat(),
            "currency": "EGP", "amount_minor": 25_000, "no_receipt_reason": "Street taxi", **extra}  # fmt: skip
    return send(client, "POST", "/api/v1/expenses", body)


def submit(client: Client, view: dict[str, Any]) -> Any:
    return send(client, "POST", f"/api/v1/expenses/{view['id']}/submit", version=f'"{view["version"]}"')


def decide(client: Client, view: dict[str, Any], decision: str = "approve", comment: str = "") -> Any:
    path = f"/api/v1/approvals/{view['approval_id']}/decide"
    return send(client, "POST", path, {"decision": decision, "comment": comment})


def codes(response: Any) -> list[str]:
    return [e["code"] for e in response.json()["errors"]]


def test_SOD_1_nobody_approves_their_own_expense(world: World) -> None:
    client = owner(world)
    sent = submit(client, spend(client, world).json()).json()
    assert (sent["status"], sent["can_decide"], sent["can_recall"]) == ("submitted", False, True)
    assert decide(client, sent).status_code in (403, 404, 409)
    with tenant_context(world.organization_id), pytest.raises(Error, match="sod1"), transaction.atomic():
        Expense.objects.filter(id=sent["id"]).update(decided_by_id=world.owner_membership_id)
    assert decide(lead(world), sent).status_code == 200
    done = client.get(f"/api/v1/expenses/{sent['id']}").json()
    assert (done["status"], bool(done["decided_by_name"]), done["can_edit"]) == ("approved", True, False)


def test_N_10_a_client_pays_back_an_expense_once(world: World) -> None:
    client = owner(world)
    waiting = submit(client, {"id": str(world.expense_id), "version": 1}).json()
    found = run(client, world)
    exceptions = [(e["code"], e["amount_minor"]) for e in found["exceptions"]]
    assert ("unapproved_expense", 12_000) in exceptions
    assert decide(lead(world), waiting).status_code == 200
    [row] = run(client, world)["proposals"]
    view = invoice(client, row["id"])
    [line] = view["lines"]
    assert (line["kind"], line["net_minor"], line["total_minor"]) == ("expense", 12_000, 13_680)
    assert run(client, world)["proposals"] == []
    # A discarded draft frees it; an issued invoice does not.
    send(client, "POST", f"/api/v1/invoices/{view['id']}/void-draft", version=f'"{view["version"]}"')
    [again] = run(client, world)["proposals"]
    assert issue(client, again["id"], again["version"]).status_code == 200
    assert run(client, world)["proposals"] == []
    assert client.get(f"/api/v1/expenses/{world.expense_id}").json()["billed"] is True


def test_an_expense_needs_a_receipt_or_a_reason_and_a_real_project(world: World) -> None:
    client = member(world)
    bare = spend(client, world, no_receipt_reason="").json()
    assert codes(submit(client, bare)) == ["receipt_required"]
    assert codes(spend(client, world, rebill=True)) == ["client_project_required"]
    assert codes(spend(client, world, project_id=str(uuid.uuid4()))) == ["not_on_team"]
    assert codes(spend(client, world, spent_on="2999-01-01")) == ["future_date"]
    assert codes(spend(client, world, description=" ")) == ["required"]
    with tenant_context(world.organization_id):
        common = {"original_name": "r.pdf", "extension": "pdf", "declared_type": "application/pdf", "max_bytes": 9}
        mine, blocked, other = (
            File.objects.create(context=context, status=status, uploaded_by_id=world.member_membership_id,
                                storage_key=uuid.uuid4().hex, **common).id
            for context, status in (("expenses.receipts", "available"), ("expenses.receipts", "quarantined"),
                                    ("personal", "available"))
        )  # fmt: skip
    assert codes(spend(client, world, receipt_id=str(blocked))) == ["file_blocked"]
    assert codes(spend(client, world, receipt_id=str(other))) == ["invalid_file"]
    kept = spend(client, world, receipt_id=str(mine), no_receipt_reason="").json()
    assert lead(world).get(f"/api/v1/files/{mine}").status_code == 404  # still a draft
    sent = submit(client, kept).json()
    assert sent["status"] == "submitted"
    assert lead(world).get(f"/api/v1/files/{mine}").status_code == 200  # who decides sees the receipt


def test_a_rejected_expense_is_corrected_and_sent_again(world: World) -> None:
    client = member(world)
    sent = submit(client, spend(client, world).json()).json()
    body = {"category": "travel", "description": "Taxi", "spent_on": today().isoformat(), "currency": "EGP",
            "amount_minor": 20_000, "no_receipt_reason": "Street taxi"}  # fmt: skip
    path = f"/api/v1/expenses/{sent['id']}"
    locked = send(client, "PUT", path, body, f'"{sent["version"]}"')
    assert problem_code(locked) == "state.invalid_transition"
    back = send(client, "POST", f"{path}/recall", version=f'"{sent["version"]}"').json()
    sent = submit(client, back).json()
    assert decide(lead(world), sent, "reject", "Too much").status_code == 200
    rejected = client.get(path).json()
    assert (rejected["status"], rejected["decision_comment"], rejected["can_edit"]) == ("rejected", "Too much", True)
    fixed = send(client, "PUT", path, body, f'"{rejected["version"]}"').json()
    assert submit(client, fixed).json()["status"] == "submitted"
    draft = spend(client, world).json()
    assert send(client, "DELETE", f"/api/v1/expenses/{draft['id']}", version='"1"').status_code == 204


def test_people_see_their_own_expenses_and_those_they_may_decide(world: World) -> None:
    client = member(world)
    draft, sent = spend(client, world).json(), submit(client, spend(client, world).json()).json()
    stranger, _ = person(world, "hr_manager")
    assert stranger.get("/api/v1/expenses?view=others").json() == []
    assert stranger.get(f"/api/v1/expenses/{sent['id']}").status_code == 404
    finance, _ = person(world, "finance_manager")
    seen = finance.get("/api/v1/expenses?view=others").json()
    assert [(e["id"], e["can_decide"]) for e in seen] == [(sent["id"], True)]
    assert finance.get(f"/api/v1/expenses/{draft['id']}").status_code == 404
