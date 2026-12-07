"""S1.4 Commercial: catalogue and pricing, proposals, the client decision link, agreements and change orders.

Rules: L-6, L-7, L-8, L-9, L-10, N-1, N-2, R-6 (and SOD-1, SOD-5 on the way). Money is in minor units.
"""

import json
import re
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pypdfium2 as pdfium
import pytest
from django.core import mail
from django.test import Client

from contexts.commercial.application import documents
from contexts.commercial.domain.pricing import LineInput, half_up, price_line, total
from contexts.commercial.domain.retainer import billable_overage, rollover
from contexts.commercial.models import AcceptanceToken
from contexts.finance.domain.tax import RateSpec, rate_on
from kernel import clock
from kernel.tenancy import tenant_context
from tests.support import World, add_member, build_world, problem_code, sign_in, sign_in_as

pytestmark = pytest.mark.django_db


def send(client: Client, method: str, path: str, body: dict[str, Any] | None = None, lock: int | None = None) -> Any:
    headers = {"If-Match": f'"{lock}"'} if lock is not None else None
    data = json.dumps(body) if body is not None else ""
    return client.generic(method, path, data, content_type="application/json", headers=headers)


@pytest.fixture
def world() -> World:
    return build_world("Commercial")


@pytest.fixture
def owner(world: World) -> Client:
    client, _ = sign_in_as(world, "owner")
    return client


@pytest.fixture
def reviewer(world: World) -> Client:
    """A second Owner: someone other than the author, with every approval permission."""
    identity, membership_id = add_member(world.organization_id, "owner")
    return sign_in(Client(), identity, membership_id, world.organization_id)


def new_opportunity(client: Client, world: World, name: str = "Campaign", company_id: str | None = None) -> str:
    company = company_id or str(world.company_id)
    body = {"name": f"{name} {uuid.uuid4().hex[:6]}", "company_id": company, "currency": "EGP"}
    response = send(client, "POST", "/api/v1/opportunities", body)
    assert response.status_code == 201, response.content
    return str(response.json()["id"])


def new_proposal(
    client: Client, world: World, *, language: str = "en", company_id: str | None = None, **line: Any
) -> dict[str, Any]:
    opportunity = new_opportunity(client, world, company_id=company_id)
    created = send(client, "POST", "/api/v1/proposals", {"opportunity_id": opportunity,
                                                         "language": language})  # fmt: skip
    assert created.status_code == 201, created.content
    p = created.json()
    lines = [{"service_id": str(world.service_id), "quantity": "10", "tax_code_id": str(world.tax_code_id), **line}]
    response = send(client, "PUT", f"/api/v1/proposals/{p['id']}/lines", {"lines": lines}, p["lock"])
    assert response.status_code == 200, response.content
    return dict(response.json())


def submit(client: Client, p: dict[str, Any]) -> dict[str, Any]:
    response = send(client, "POST", f"/api/v1/proposals/{p['id']}/submit", lock=p["lock"])
    assert response.status_code == 200, response.content
    return dict(response.json())


def send_to_client(client: Client, p: dict[str, Any]) -> tuple[dict[str, Any], str]:
    mail.outbox.clear()
    response = send(client, "POST", f"/api/v1/proposals/{p['id']}/send", {"email": "mona@client.example"}, p["lock"])
    assert response.status_code == 200, response.content
    match = re.search(r"/decide/([A-Za-z0-9_-]+)", str(mail.outbox[-1].body))
    assert match, mail.outbox[-1].body
    return dict(response.json()), match.group(1)


def decide(token: str, accept: bool = True, **extra: Any) -> Any:
    body = {"accept": accept, "name": "Mona Hassan", **extra}
    return send(Client(), "POST", f"/api/v1/public/decisions/{token}", body)


def accepted_proposal(client: Client, world: World) -> dict[str, Any]:
    p, token = send_to_client(client, submit(client, new_proposal(client, world)))
    assert decide(token).status_code == 200
    return dict(client.get(f"/api/v1/proposals/{p['id']}").json())


# pricing, tax and numbering ------------------------------------------------------------------------------------


def test_lines_round_half_up_per_line_and_totals_are_sums_of_rounded_lines() -> None:
    line = price_line(LineInput(Decimal("1.5"), 333, 1000, 1400))  # 499.5 -> 500; discount 50; tax 63
    assert (line.gross_minor, line.discount_minor, line.net_minor, line.tax_minor, line.total_minor) == (
        500, 50, 450, 63, 513,
    )  # fmt: skip
    lines = [price_line(LineInput(Decimal("0.5"), 1, 0, 0)) for _ in range(3)]  # each 0.5 -> 1
    assert total(lines, [0, 0, 0]).gross_minor == 3  # not round(1.5) = 2
    assert half_up(Decimal("-2.5")) == -3  # symmetric for reductions in change orders
    with pytest.raises(ValueError, match="invalid_discount"):
        price_line(LineInput(Decimal(1), 100, 10_001, 0))


def test_tax_rate_follows_the_document_date() -> None:
    rates = [RateSpec(1000, date(2020, 1, 1)), RateSpec(1400, date(2026, 7, 1))]
    assert rate_on(rates, date(2026, 6, 30)) == 1000
    assert rate_on(rates, date(2026, 7, 1)) == 1400
    assert rate_on(rates, date(2019, 12, 31)) is None


def test_document_numbers_are_sequential_per_legal_entity(owner: Client, world: World) -> None:
    first, second = new_proposal(owner, world), new_proposal(owner, world)
    a, b = int(first["number"].rsplit("-", 1)[1]), int(second["number"].rsplit("-", 1)[1])
    assert first["number"].startswith(f"NA-PR-{clock.now().year}-")
    assert b == a + 1


def test_catalogue_price_and_entity_tax_are_applied_on_the_server(owner: Client, world: World) -> None:
    p = new_proposal(owner, world)
    line = p["lines"][0]
    assert (line["unit_price_minor"], line["list_price_minor"], line["custom_price"]) == (150_000, 150_000, False)
    assert (p["gross_minor"], p["tax_minor"], p["total_minor"], p["taxes"]) == (
        1_500_000, 210_000, 1_710_000, {"1400": 210_000},
    )  # fmt: skip
    foreign_tax = send(
        owner,
        "POST",
        f"/api/v1/proposals/{p['id']}/preview",
        {"lines": [{"service_id": str(world.service_id), "tax_code_id": str(uuid.uuid4())}]},
    )
    assert foreign_tax.status_code == 422
    assert problem_code(foreign_tax) == "validation.invalid"


# L-6 -----------------------------------------------------------------------------------------------------------


def test_L_6_only_draft_or_returned_proposals_are_editable_otherwise_a_linked_version(
    owner: Client, world: World
) -> None:
    p = submit(owner, new_proposal(owner, world))
    assert p["status"] == "approved"
    edit = send(owner, "PATCH", f"/api/v1/proposals/{p['id']}", {"title": "Changed"}, p["lock"])
    lines = send(owner, "PUT", f"/api/v1/proposals/{p['id']}/lines", {"lines": []}, p["lock"])
    assert (edit.status_code, problem_code(edit)) == (409, "state.invalid_transition")
    assert problem_code(lines) == "state.invalid_transition"
    revised = send(owner, "POST", f"/api/v1/proposals/{p['id']}/new-version")
    assert revised.status_code == 201
    v2 = revised.json()
    assert (v2["version"], v2["parent_id"], v2["status"], v2["number"]) == (2, p["id"], "draft", p["number"])
    assert len(v2["lines"]) == 1
    assert owner.get(f"/api/v1/proposals/{p['id']}").json()["status"] == "superseded"
    stale = send(owner, "PATCH", f"/api/v1/proposals/{v2['id']}", {"title": "Changed"}, v2["lock"] + 1)
    assert stale.status_code == 412


# L-7 -----------------------------------------------------------------------------------------------------------


def test_L_7_discount_above_threshold_needs_approval_by_another_person_with_a_comment(
    owner: Client, reviewer: Client, world: World
) -> None:
    within = submit(owner, new_proposal(owner, world, discount_bp=300))  # threshold 3% by default
    assert within["status"] == "approved"
    p = submit(owner, new_proposal(owner, world, discount_bp=1000))
    assert (p["status"], p["needs_approval"], p["effective_discount_bp"]) == ("submitted", True, 1000)
    own = send(owner, "POST", f"/api/v1/proposals/{p['id']}/review", {"decision": "approve"}, p["lock"])
    assert (own.status_code, problem_code(own)) == (403, "policy.sod_violation")
    returned = send(reviewer, "POST", f"/api/v1/proposals/{p['id']}/review", {"decision": "return"}, p["lock"])
    assert problem_code(returned) == "validation.invalid"  # a comment is required
    rep, _ = sign_in_as(world, "sales_rep")
    forbidden = send(rep, "POST", f"/api/v1/proposals/{p['id']}/review", {"decision": "approve"}, p["lock"])
    assert forbidden.status_code == 403
    approved = send(reviewer, "POST", f"/api/v1/proposals/{p['id']}/review",
                    {"decision": "approve", "comment": "Strategic client"}, p["lock"])  # fmt: skip
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


# L-8 and the decision link -------------------------------------------------------------------------------------


def test_L_8_agreement_only_from_an_approved_proposal_the_client_accepted_and_only_once(
    owner: Client, world: World
) -> None:
    draft = new_proposal(owner, world)
    early = send(
        owner, "POST", "/api/v1/agreements", {"proposal_id": draft["id"], "kind": "fixed", "confirm_won": True}
    )
    assert problem_code(early) == "state.invalid_transition"
    unsent = send(owner, "POST", f"/api/v1/proposals/{draft['id']}/send", {"email": "x@client.example"}, draft["lock"])
    assert problem_code(unsent) == "state.invalid_transition"  # only an approved proposal goes to the client

    p = accepted_proposal(owner, world)
    assert (p["status"], p["decided_by_name"]) == ("accepted", "Mona Hassan")
    unconfirmed = send(owner, "POST", "/api/v1/agreements", {"proposal_id": p["id"], "kind": "fixed"})
    assert problem_code(unconfirmed) == "state.confirmation_required"  # it marks the opportunity won (L-4)
    created = send(owner, "POST", "/api/v1/agreements", {"proposal_id": p["id"], "kind": "fixed", "confirm_won": True})
    assert created.status_code == 201, created.content
    agreement = created.json()
    assert (agreement["status"], agreement["proposal_id"], agreement["versions"][0]["total_minor"]) == (
        "draft", p["id"], 1_710_000,
    )  # fmt: skip
    again = send(owner, "POST", "/api/v1/agreements", {"proposal_id": p["id"], "kind": "fixed", "confirm_won": True})
    assert problem_code(again) == "state.invalid_transition"
    opportunity = owner.get(f"/api/v1/opportunities/{p['opportunity_id']}").json()
    assert opportunity["frozen"]
    assert opportunity["stage"]["outcome"] == "won"
    assert owner.get(f"/api/v1/companies/{world.company_id}").json()["lifecycle"] == "client"


def test_decision_link_is_single_use_hashed_and_answers_alike_for_bad_tokens(owner: Client, world: World) -> None:
    p, token = send_to_client(owner, submit(owner, new_proposal(owner, world, language="ar")))
    assert token not in json.dumps(p)  # the sender never sees the link
    with tenant_context(world.organization_id):
        stored = AcceptanceToken.objects.get(target_id=p["id"])
    assert stored.token_hash != token
    assert len(stored.token_hash) == 64
    page = Client().get(f"/api/v1/public/decisions/{token}")
    assert page.status_code == 200
    assert page["Cache-Control"] == "no-store"
    assert page.json()["language"] == "ar"
    assert page.json()["total_minor"] == 1_710_000
    pdf = Client().get(f"/api/v1/public/decisions/{token}/pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    no_reason = decide(token, accept=False)
    assert problem_code(no_reason) == "validation.invalid"  # declining needs a reason
    assert decide(token, accept=False, comment="Over budget").status_code == 200
    with tenant_context(world.organization_id):
        stored.refresh_from_db()
    assert (stored.decision, stored.signer_name, stored.used_at is not None) == ("declined", "Mona Hassan", True)

    other_org = build_world("Other").organization_id
    forged = documents_token(other_org)
    answers = {
        "used": decide(token),
        "malformed": decide("not-a-token"),
        "random": decide(forged),
        "wrong-tenant": Client().get(f"/api/v1/public/decisions/{token[:22]}{forged[22:]}"),
    }
    assert {name: (r.status_code, problem_code(r)) for name, r in answers.items()} == {
        name: (404, "not_found") for name in answers
    }


def documents_token(organization_id: uuid.UUID) -> str:
    import base64
    import secrets

    return base64.urlsafe_b64encode(organization_id.bytes + secrets.token_bytes(32)).rstrip(b"=").decode()


def test_decision_link_expires_with_the_proposal(owner: Client, world: World) -> None:
    p, token = send_to_client(owner, submit(owner, new_proposal(owner, world)))
    with tenant_context(world.organization_id):
        AcceptanceToken.objects.filter(target_id=p["id"]).update(expires_at=clock.now())
    assert decide(token).status_code == 404


# L-9 -----------------------------------------------------------------------------------------------------------


def test_L_9_only_a_won_opportunity_becomes_an_agreement_once(owner: Client, world: World) -> None:
    opportunity = new_opportunity(owner, world)
    body = {"opportunity_id": opportunity, "kind": "tm"}
    assert problem_code(send(owner, "POST", "/api/v1/agreements", body)) == "state.confirmation_required"
    created = send(owner, "POST", "/api/v1/agreements", {**body, "confirm_won": True})
    assert created.status_code == 201
    assert created.json()["kind"] == "tm"
    again = send(owner, "POST", "/api/v1/agreements", {**body, "confirm_won": True})
    assert problem_code(again) in {"state.invalid_transition"}
    lost = new_opportunity(owner, world, "Lost")
    stages = {s["outcome"]: s["id"] for s in owner.get("/api/v1/crm/pipelines").json()[0]["stages"]}
    moved = send(owner, "POST", f"/api/v1/opportunities/{lost}/move-stage",
                 {"stage_id": stages["lost"], "confirmed": True, "lost_reason": "Budget"}, 1)  # fmt: skip
    assert moved.status_code == 200
    refused = send(owner, "POST", "/api/v1/agreements", {"opportunity_id": lost, "kind": "tm", "confirm_won": True})
    assert problem_code(refused) == "state.invalid_transition"


# L-10 and SOD-5 ------------------------------------------------------------------------------------------------


def draft_agreement(client: Client, world: World) -> dict[str, Any]:
    created = send(
        client,
        "POST",
        "/api/v1/agreements",
        {"opportunity_id": new_opportunity(client, world), "kind": "fixed", "confirm_won": True},
    )
    a = created.json()
    body = {
        "lines": [{"service_id": str(world.service_id), "quantity": "4", "tax_code_id": str(world.tax_code_id)}],
        "billing": [{"due_date": "2027-02-01", "description": "Deposit", "amount_minor": 684_000}],
    }
    response = send(client, "PATCH", f"/api/v1/agreements/{a['id']}", body, a["lock"])
    assert response.status_code == 200, response.content
    return dict(response.json())


def test_L_10_approval_by_another_person_freezes_terms_and_never_returns_to_draft(
    owner: Client, reviewer: Client, world: World
) -> None:
    a = draft_agreement(owner, world)
    assert a["versions"][0]["total_minor"] == 684_000
    under = send(owner, "PATCH", f"/api/v1/agreements/{a['id']}",
                 {"billing": [{"due_date": "2027-02-01", "amount_minor": 1}]}, a["lock"])  # fmt: skip
    mismatch = send(owner, "POST", f"/api/v1/agreements/{a['id']}/submit", lock=under.json()["lock"])
    assert problem_code(mismatch) == "validation.invalid"  # a fixed fee is billed in full
    a = send(
        owner,
        "PATCH",
        f"/api/v1/agreements/{a['id']}",
        {"billing": [{"due_date": "2027-02-01", "amount_minor": 684_000}]},
        under.json()["lock"],
    ).json()
    a = send(owner, "POST", f"/api/v1/agreements/{a['id']}/submit", lock=a["lock"]).json()
    own = send(owner, "POST", f"/api/v1/agreements/{a['id']}/review", {"decision": "approve"}, a["lock"])
    assert (own.status_code, problem_code(own)) == (403, "policy.sod_violation")
    approved = send(reviewer, "POST", f"/api/v1/agreements/{a['id']}/review", {"decision": "approve"}, a["lock"])
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    a = approved.json()
    frozen = send(owner, "PATCH", f"/api/v1/agreements/{a['id']}", {"terms_en": "New terms"}, a["lock"])
    back = send(reviewer, "POST", f"/api/v1/agreements/{a['id']}/review", {"decision": "return", "comment": "x"},
                a["lock"])  # fmt: skip
    assert problem_code(frozen) == problem_code(back) == "state.invalid_transition"
    active = send(owner, "POST", f"/api/v1/agreements/{a['id']}/activate", lock=a["lock"])
    assert active.json()["status"] == "active"


def test_change_order_creates_a_new_version_after_client_approval_and_keeps_history(
    owner: Client, reviewer: Client, world: World
) -> None:
    path = f"/api/v1/agreements/{world.agreement_id}"
    before = owner.get(path).json()
    co = send(owner, "GET", f"/api/v1/change-orders/{world.change_order_id}").json()
    co = send(owner, "PUT", f"/api/v1/change-orders/{co['id']}/lines",
              {"lines": [{"service_id": str(world.service_id), "quantity_delta": "2.5"}],
               "billing_date": "2027-03-01"}, co["lock"]).json()  # fmt: skip
    assert co["delta_total_minor"] == 375_000
    co = send(owner, "POST", f"/api/v1/change-orders/{co['id']}/submit", lock=co["lock"]).json()
    own = send(owner, "POST", f"/api/v1/change-orders/{co['id']}/review", {"decision": "approve"}, co["lock"])
    assert problem_code(own) == "policy.sod_violation"
    co = send(reviewer, "POST", f"/api/v1/change-orders/{co['id']}/review", {"decision": "approve"}, co["lock"]).json()
    early = send(owner, "POST", f"/api/v1/change-orders/{co['id']}/apply", lock=co["lock"])
    assert problem_code(early) == "state.invalid_transition"  # the client has not approved yet
    mail.outbox.clear()
    co = send(owner, "POST", f"/api/v1/change-orders/{co['id']}/send", {"email": "mona@client.example"},
              co["lock"]).json()  # fmt: skip
    token = re.search(r"/decide/([A-Za-z0-9_-]+)", str(mail.outbox[-1].body))
    assert token
    assert decide(token.group(1)).status_code == 200
    co = owner.get(f"/api/v1/change-orders/{co['id']}").json()
    applied = send(owner, "POST", f"/api/v1/change-orders/{co['id']}/apply", lock=co["lock"])
    assert applied.status_code == 200, applied.content
    after = applied.json()
    v2, v1 = after["versions"][0], after["versions"][1]
    assert (after["current_version"], v2["status"], v2["change_order_id"], v1["status"]) == (
        2, "approved", co["id"], "superseded",
    )  # fmt: skip
    assert v1["lines"] == before["versions"][0]["lines"]
    assert v1["total_minor"] == before["versions"][0]["total_minor"]
    assert v2["lines"][0]["quantity"] == "12.500"  # 10 + 2.5 hours
    assert v2["billing"][-1] == {"due_date": "2027-03-01", "description": f"{co['number']}: {co['title']}",
                                 "amount_minor": 427_500}  # with its 14% VAT, as every item  # fmt: skip
    twice = send(owner, "POST", f"/api/v1/change-orders/{co['id']}/apply", lock=co["lock"] + 1)
    assert problem_code(twice) == "state.invalid_transition"


# N-1 and N-2 ---------------------------------------------------------------------------------------------------


def test_N_1_retainer_overage_is_billed_only_under_overage_terms_or_a_change_order() -> None:
    allowance = Decimal(40)
    consumed = allowance * Decimal("1.10")  # 110 % of the allowance
    assert billable_overage(consumed, allowance, None, Decimal(0)) == (Decimal(0), 0)  # no terms: reported only
    assert billable_overage(consumed, allowance, 50_000, Decimal(0)) == (Decimal(4), 200_000)
    assert billable_overage(consumed, allowance, 50_000, Decimal(4)) == (Decimal(0), 0)  # the change order bills it
    assert billable_overage(Decimal(30), allowance, 50_000, Decimal(0)) == (Decimal(0), 0)


def test_N_2_allowance_rollover_follows_the_agreement_rule() -> None:
    assert rollover(Decimal(6), "cap", Decimal(4)) == Decimal(4)
    assert rollover(Decimal(6), "full", None) == Decimal(6)
    assert rollover(Decimal(6), "none", None) == Decimal(0)
    assert rollover(Decimal(-2), "full", None) == Decimal(0)


def test_retainer_terms_are_validated_on_the_agreement(owner: Client, world: World) -> None:
    created = send(
        owner,
        "POST",
        "/api/v1/agreements",
        {"opportunity_id": new_opportunity(owner, world), "kind": "retainer", "confirm_won": True},
    )
    a = created.json()
    cap = send(owner, "PATCH", f"/api/v1/agreements/{a['id']}", {"rollover_rule": "cap"}, a["lock"])
    assert problem_code(cap) == "validation.invalid"
    ok = send(owner, "PATCH", f"/api/v1/agreements/{a['id']}",
              {"rollover_rule": "cap", "rollover_cap": "4", "retainer_fee_minor": 2_000_000,
               "overage_rate_minor": 50_000,
               "lines": [{"service_id": str(world.service_id), "quantity": "40"}]}, a["lock"])  # fmt: skip
    version = ok.json()["versions"][0]
    assert (version["rollover_rule"], version["rollover_cap"], version["lines"][0]["allowance"]) == (
        "cap",
        "4.000",
        True,
    )


# R-6 -----------------------------------------------------------------------------------------------------------


def _text_and_boxes(pdf: bytes) -> tuple[str, float, list[tuple[str, float, float]]]:
    document = pdfium.PdfDocument(pdf)
    page = document[0]
    text_page = page.get_textpage()
    text = text_page.get_text_range()
    chars = [(text_page.get_text_range(i, 1), *text_page.get_charbox(i)[::2]) for i in range(text_page.count_chars())]
    return text, page.get_width(), chars


def test_R_6_arabic_pdf_keeps_logical_order_isolated_codes_and_arabic_indic_digits(owner: Client, world: World) -> None:
    p = new_proposal(owner, world, language="ar", description_ar="تصميم حملة TikTok", quantity="10")
    response = owner.get(f"/api/v1/proposals/{p['id']}/pdf")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    text, width, chars = _text_and_boxes(response.content)
    # What text extraction can prove (pdfium): codes stay whole, digits are Arabic-Indic, Latin words and Arabic words
    # without lam-alef ligatures read in logical order. (Ligature glyphs extract with their letters swapped and
    # mixed-direction cells in visual word order: a limit of extraction, not of rendering; see S1.4 report.)
    assert p["number"] in text
    for word in ("تصميم", "حملة", "TikTok", "العميل", "المجموع الفرعي"):
        assert word in text
    assert documents.money(1_710_000, "EGP", "ar").split()[0] in text  # ١٧٬١٠٠٫٠٠
    assert "17,100.00" not in text
    assert not re.search(r"[0-9],[0-9]{3}", text)  # no Western-formatted amounts in an Arabic document
    heading = [x1 for ch, _, x1 in chars if ch in "عرض سعر"]
    assert max(heading) > width * 0.75  # right-to-left layout: the heading sits at the right margin

    english = new_proposal(owner, world, language="en")
    text_en, width_en, chars_en = _text_and_boxes(owner.get(f"/api/v1/proposals/{english['id']}/pdf").content)
    assert "17,100.00 EGP" in text_en
    assert english["number"] in text_en
    assert min(x0 for ch, x0, _ in chars_en if ch == "P") < width_en * 0.25


# COST ------------------------------------------------------------------------------------------------------------


def test_margin_and_cost_rates_are_visible_only_with_COST(owner: Client, world: World) -> None:
    saved = send(owner, "POST", "/api/v1/commercial/cost-rates",
                 {"job_role_id": str(world.job_role_id), "currency": "EGP", "cost_minor": 50_000,
                  "valid_from": "2020-01-01"})  # fmt: skip
    assert saved.status_code == 201
    rep, _ = sign_in_as(world, "sales_rep")
    company = send(rep, "POST", "/api/v1/companies", {"name": {"en": f"Rep client {uuid.uuid4().hex[:6]}"}})
    assert company.status_code == 201, company.content
    p = new_proposal(rep, world, company_id=company.json()["id"])  # the rep's own proposal (scope O)
    assert p["margin_bp"] is None  # no COST: no margin
    assert owner.get(f"/api/v1/proposals/{p['id']}").json()["margin_bp"] == 6667  # 10 h at 500 cost, 1,500 each
    assert rep.get("/api/v1/commercial/cost-rates").status_code == 403


def test_renewal_reminders_fall_due_within_the_notice_period(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import timedelta

    from contexts.commercial.application import agreements
    from contexts.commercial.models import Agreement, AgreementVersion
    from kernel import outbox

    emitted: list[tuple[str, dict[str, Any]]] = []
    # The app role may only insert into the outbox (never read it), so the emitted events are captured here.
    monkeypatch.setattr(outbox, "emit", lambda kind, payload: emitted.append((kind, dict(payload))))
    with tenant_context(world.organization_id):
        Agreement.objects.filter(id=world.agreement_id).update(status="active")
        end = date(2027, 6, 30)
        AgreementVersion.objects.filter(agreement_id=world.agreement_id).update(end_date=end, renewal_notice_days=30)
        assert agreements.renewal_reminders(end - timedelta(days=31)) == 0  # before the notice period
        assert agreements.renewal_reminders(end - timedelta(days=30)) == 1  # first day of the notice period
        assert agreements.renewal_reminders(end) == 1  # still due on the last day
        assert agreements.renewal_reminders(end + timedelta(days=1)) == 0  # ended: no reminder
        Agreement.objects.filter(id=world.agreement_id).update(status="approved")
        assert agreements.renewal_reminders(end - timedelta(days=10)) == 0  # only active agreements
    assert [kind for kind, _ in emitted] == ["commercial.agreement_renewal_due"] * 2
    assert emitted[0][1]["agreement_id"] == str(world.agreement_id)
    assert emitted[0][1]["end_date"] == "2027-06-30"
