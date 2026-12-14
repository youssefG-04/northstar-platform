"""S1.9: the client portal. Client users see only their own client and only what was published to them (SOD-8);
decisions stay with the version the client read (N-4); comments are internal unless their author says otherwise
(N-19)."""

import re
import uuid
from typing import Any

import pytest
from django.core import mail
from django.test import Client

from contexts.delivery.models import Deliverable
from contexts.iam.models import Identity, Membership
from contexts.portal.domain import accent
from kernel import clock
from kernel.events import dispatch_event
from kernel.tenancy import tenant_context
from northstar.api import api
from tests.support import World, add_member, build_world, join_client, make_identity, problem_code, sign_in
from tests.test_delivery import owner, send

pytestmark = pytest.mark.django_db


@pytest.fixture
def world() -> World:
    return build_world("Portal")


def client_user(world: World, company_id: uuid.UUID | None = None) -> tuple[Client, uuid.UUID]:
    identity, membership_id = add_member(world.organization_id, "client_user")
    join_client(world.organization_id, company_id or world.client_id, membership_id)
    return sign_in(Client(), identity, membership_id, world.organization_id), membership_id


def detail(client: Client, world: World) -> Any:
    return client.get(f"/api/v1/portal/approvals/deliverable/{world.client_review_id}")


def decide(client: Client, world: World, **body: Any) -> Any:
    path = f"/api/v1/portal/approvals/deliverable/{world.client_review_id}/decide"
    return send(client, "POST", path, {"version": 1, "approve": True, **body})


# SOD-8 -------------------------------------------------------------------------------------------------------------

# Every field a client can receive. A new one is a conscious decision: add it here, and nowhere internal.
PORTAL_FIELDS = {
    "PortalHome": {"agency_name", "client_name_en", "client_name_ar", "has_logo", "accent_light", "accent_dark",
                   "waiting", "owed"},
    "PortalItem": {"kind", "id", "version", "title", "number", "status", "due_on", "currency", "total_minor", "at"},
    "PortalOwed": {"currency", "owed_minor", "overdue_minor"},
    "PortalApproval": {"item", "message", "from_name", "decided_by_name", "project_name", "link", "file_name",
                       "file_type", "comments", "lines"},
    "PortalComment": {"id", "author_name", "from_client", "body", "created_at"},
    "PortalLine": {"description", "quantity", "total_minor"},
    "PortalInvoice": {"id", "number", "seller_name_en", "seller_name_ar", "issue_date", "due_date", "currency",
                      "total_minor", "paid_minor", "credited_minor", "owed_minor", "status"},
    "PortalStatement": {"currency", "owed_minor", "overdue_minor", "lines"},
    "PortalStatementLine": {"kind", "on", "reference", "amount_minor", "balance_minor"},
}  # fmt: skip


def _refs(node: Any) -> set[str]:
    if isinstance(node, dict):
        found = {node["$ref"].rsplit("/", 1)[1]} if "$ref" in node else set()
        return found.union(*(_refs(v) for v in node.values()))
    if isinstance(node, list):
        return set().union(*(_refs(v) for v in node))
    return set()


def test_SOD_8_the_portal_answers_only_with_allowlisted_fields() -> None:
    schema = api.get_openapi_schema()
    components = schema["components"]["schemas"]
    responses = {
        name for path, item in schema["paths"].items() if path.startswith("/api/v1/portal/")
        for op in item.values() for name in _refs(op.get("responses", {}))
    }  # fmt: skip
    seen, todo = set(), set(responses)
    while todo:
        name = todo.pop()
        seen.add(name)
        todo |= _refs(components[name]) - seen
    assert {n: set(components[n]["properties"]) for n in seen} == PORTAL_FIELDS
    every = set().union(*PORTAL_FIELDS.values())
    for word in (
        "cost",
        "margin",
        "salary",
        "rate",
        "email",
        "internal",
        "note",
        "budget",
        "minutes",
        "client_visible",
    ):
        assert not [f for f in every if word in f], word


def test_SOD_8_client_users_have_only_the_portal(world: World) -> None:
    client, _ = client_user(world)
    for path in (
        "/api/v1/deliverables",
        "/api/v1/notifications",
        "/api/v1/deliverable-types",
        "/api/v1/invoices",
        f"/api/v1/deliverables/{world.shared_deliverable_id}/client",
        "/api/v1/approvals/inbox",
    ):
        assert problem_code(client.get(path)) == "policy.forbidden", path
    assert client.get("/api/v1/portal/home").status_code == 200
    assert problem_code(owner(world).get("/api/v1/portal/home")) == "policy.forbidden"  # staff use the staff app


def test_SOD_8_a_client_sees_only_its_own_company(world: World) -> None:
    mine, _ = client_user(world)
    home = mine.get("/api/v1/portal/home").json()
    assert home["client_name_en"].startswith("Delta Retail")
    # what has a date comes first (a proposal is valid until a day)
    titles = [(i["kind"], i["title"]) for i in home["waiting"]]
    assert titles == [("proposal", "Next campaign"), ("deliverable", "Reel")]
    assert [o["owed_minor"] for o in home["owed"]] == [5_000]  # 114.00 less 14.00 credited and 50.00 paid
    other, _ = client_user(world, world.company_id)  # a client of the same agency
    assert other.get("/api/v1/portal/home").json()["waiting"] == []
    assert other.get("/api/v1/portal/invoices").json() == []
    assert detail(other, world).status_code == 404
    assert decide(other, world).status_code == 404
    assert other.get(f"/api/v1/portal/invoices/{world.issued_invoice_id}/pdf").status_code == 404


def test_SOD_8_only_what_was_sent_reaches_the_client(world: World) -> None:
    client, _ = client_user(world)
    [invoice] = client.get("/api/v1/portal/invoices").json()  # the draft is not there
    assert (invoice["id"], invoice["status"], invoice["owed_minor"]) == (str(world.issued_invoice_id), "due", 5_000)
    [statement] = client.get("/api/v1/portal/statements").json()
    assert [(line["kind"], line["amount_minor"], line["balance_minor"]) for line in statement["lines"]][::-1] == [
        ("invoice", 11_400, 11_400), ("credit_note", -1_400, 10_000), ("payment", -5_000, 5_000)
    ]  # fmt: skip
    pdf = client.get(f"/api/v1/portal/invoices/{world.issued_invoice_id}/pdf?lang=ar")
    assert (pdf.status_code, pdf["Content-Type"]) == (200, "application/pdf")
    assert client.get(f"/api/v1/portal/invoices/{world.invoice_id}/pdf").status_code == 404
    assert client.get(f"/api/v1/portal/approvals/proposal/{world.proposal_id}").status_code == 404  # a draft
    # a withdrawn request leaves the portal at once
    assert send(owner(world), "POST", f"/api/v1/deliverables/{world.shared_deliverable_id}/client-reviews/withdraw")
    assert detail(client, world).status_code == 404


# N-19 and N-4 --------------------------------------------------------------------------------------------------------


def test_N_19_comments_are_internal_unless_their_author_shares_them(world: World) -> None:
    staff, client = owner(world), client_user(world)[0]
    path = f"/api/v1/deliverables/{world.shared_deliverable_id}/comments"
    assert (
        send(staff, "POST", path, {"body": "Use the brighter logo next time"}).json()["comments"][-1]["client_visible"]
        is False
    )
    seen = [c["body"] for c in detail(client, world).json()["comments"]]
    assert seen == ["Visible to the client"]
    answer = send(client, "POST", f"/api/v1/portal/approvals/deliverable/{world.client_review_id}/comments",
                  {"comment": "Can the logo be bigger?"})  # fmt: skip
    assert [c["from_client"] for c in answer.json()["comments"]] == [False, True]
    side = staff.get(f"/api/v1/deliverables/{world.shared_deliverable_id}/client").json()
    assert [(c["body"], c["client_visible"], c["from_client"]) for c in side["comments"]][-1] == (
        "Can the logo be bigger?", True, True,
    )  # fmt: skip


def test_N_4_a_decision_names_the_version_the_client_read(world: World) -> None:
    client, _ = client_user(world)
    assert problem_code(decide(client, world, version=2)) == "conflict.version_mismatch"
    assert problem_code(decide(client, world, approve=False)) == "validation.invalid"  # changes need a comment
    done = decide(client, world, approve=False, comment="Warmer colours, please")
    assert (done.status_code, done.json()["item"]["status"]) == (200, "changes_requested")
    assert problem_code(decide(client, world)) == "state.invalid_transition"  # decided once
    with tenant_context(world.organization_id):
        d = Deliverable.objects.get(id=world.shared_deliverable_id)
    assert (d.status, d.current_version) == ("changes_requested", 2)  # the work goes on in a new version
    side = owner(world).get(f"/api/v1/deliverables/{world.shared_deliverable_id}/client").json()
    assert (side["reviews"][0]["status"], side["can_request"]) == ("changes_requested", False)
    assert client.get("/api/v1/portal/approvals?waiting=false").json()[0]["status"] == "changes_requested"


def test_only_a_version_approved_internally_goes_to_the_client(world: World) -> None:
    staff = owner(world)
    path = f"/api/v1/deliverables/{world.deliverable_id}/client-reviews"
    assert problem_code(send(staff, "POST", path, {"number": 1})) == "state.invalid_transition"  # a draft
    path = f"/api/v1/deliverables/{world.ready_deliverable_id}/client-reviews"
    assert problem_code(send(staff, "POST", path, {"number": 2})) == "conflict.version_mismatch"
    sent = send(staff, "POST", path, {"number": 1, "message": "Final cut", "due_on": clock.now().date().isoformat()})
    assert (sent.status_code, sent.json()["reviews"][0]["status"], sent.json()["can_request"]) == (201, "open", False)
    assert problem_code(send(staff, "POST", path, {"number": 1})) == "state.invalid_transition"  # sent already
    client, _ = client_user(world)
    assert [i["title"] for i in client.get("/api/v1/portal/approvals").json()] == ["Story", "Next campaign", "Reel"]
    # the asset's file reaches only its client
    assert client.get(f"/api/v1/portal/approvals/deliverable/{world.client_review_id}/file").status_code == 302


def test_the_client_accepts_a_proposal_of_the_version_it_read(world: World) -> None:
    client, _ = client_user(world)
    path = f"/api/v1/portal/approvals/proposal/{world.sent_proposal_id}"
    view = client.get(path).json()
    version = view["item"]["version"]
    assert view["item"]["status"] == "open"
    assert view["from_name"].startswith("Nile Agency")
    assert problem_code(send(client, "POST", f"{path}/decide", {"version": version + 1, "approve": True})) == (
        "conflict.version_mismatch"
    )
    assert problem_code(send(client, "POST", f"{path}/decide", {"version": version, "approve": False})) == (
        "validation.invalid"
    )
    done = send(client, "POST", f"{path}/decide", {"version": version, "approve": True})
    assert (done.status_code, done.json()["item"]["status"]) == (200, "approved")
    proposal = owner(world).get(f"/api/v1/proposals/{world.sent_proposal_id}").json()
    assert proposal["status"] == "accepted"
    pdf = client.get(f"/api/v1/portal/documents/proposal/{world.sent_proposal_id}/pdf")
    assert pdf.status_code == 200


def test_a_proposal_reads_in_the_language_of_the_portal_whatever_it_was_written_in(world: World) -> None:
    """S1.13 part 5d: an Arabic reader sees the agency's Arabic name and the lines' Arabic descriptions, as in the PDF
    the page links to; each falls back to the other language when it is blank."""
    from contexts.commercial.models import Proposal
    from contexts.finance.models import LegalEntity

    with tenant_context(world.organization_id):
        proposal = Proposal.objects.get(id=world.sent_proposal_id)
        assert proposal.language == "en"
        LegalEntity.objects.filter(id=proposal.legal_entity_id).update(name_ar="وكالة النيل")
    client, _ = client_user(world)
    path = f"/api/v1/portal/approvals/proposal/{world.sent_proposal_id}"
    assert client.get(path, HTTP_ACCEPT_LANGUAGE="ar").json()["from_name"] == "وكالة النيل"
    assert client.get(path, HTTP_ACCEPT_LANGUAGE="en").json()["from_name"].startswith("Nile Agency")


# people and messages ------------------------------------------------------------------------------------------------


def test_an_invited_client_user_joins_their_client_and_can_be_removed(
    world: World, django_capture_on_commit_callbacks: Any
) -> None:
    captured = django_capture_on_commit_callbacks
    staff = owner(world)
    address = f"amira-{uuid.uuid4().hex[:6]}@delta.example"
    path = f"/api/v1/companies/{world.client_id}/portal-users"
    mail.outbox.clear()
    with captured(execute=True):  # the invitation is e-mailed once it is saved
        rows = send(staff, "POST", path, {"email": address}).json()
    assert [r["status"] for r in rows if r["email"] == address] == ["invited"]
    link = re.search(r"http://localhost:5174/invitations/accept\?token=(\S+)", str(mail.outbox[-1].body))
    assert link, mail.outbox[-1].body
    identity = make_identity(address)
    browser = sign_in(Client(), identity)
    assert send(browser, "POST", "/api/v1/invitations/accept", {"token": link.group(1)}).status_code == 200
    assert browser.get("/api/v1/portal/home").json()["client_name_en"].startswith("Delta Retail")
    [row] = [r for r in staff.get(path).json() if r["email"] == address]
    assert row["status"] == "active"
    # inviting someone who is already a member is refused
    assert problem_code(send(staff, "POST", path, {"email": address})) == "validation.invalid"
    send(staff, "DELETE", f"{path}/{row['id']}")
    assert browser.get("/api/v1/portal/home").status_code in (401, 403)
    with tenant_context(world.organization_id):
        assert Membership.objects.get(identity=identity).status == "left"


def test_an_invited_client_user_without_a_login_claims_the_invitation(
    world: World, django_capture_on_commit_callbacks: Any
) -> None:
    """The e-mailed link proves the address: they choose a name and a password and are signed in to the portal."""
    staff = owner(world)
    path = f"/api/v1/companies/{world.client_id}/portal-users"

    def invite(address: str) -> str:
        mail.outbox.clear()
        with django_capture_on_commit_callbacks(execute=True):
            send(staff, "POST", path, {"email": address})
        link = re.search(r"/invitations/accept\?token=(\S+)", str(mail.outbox[-1].body))
        assert link
        return link.group(1)

    address = f"nour-{uuid.uuid4().hex[:6]}@delta.example"
    token = invite(address)
    claim = "/api/v1/invitations/claim"
    body = {"token": token, "name": "Nour Adel", "password": "a long portal passphrase 42"}
    # a cross-site form cannot claim it for them
    assert problem_code(send(Client(enforce_csrf_checks=True), "POST", claim, body)) == "auth.csrf_failed"
    browser = Client()
    assert problem_code(send(browser, "POST", claim, {**body, "token": "x" + token[1:]})) == "not_found"
    weak = send(browser, "POST", claim, {**body, "password": "123"})
    assert problem_code(weak) == "validation.invalid"
    assert {e["field"] for e in weak.json()["errors"]} == {"password"}
    assert problem_code(send(browser, "POST", claim, {**body, "name": " "})) == "validation.invalid"
    answer = send(browser, "POST", claim, body)
    assert answer.status_code == 200, answer.content
    assert answer.json()["id"] == str(world.organization_id)
    assert browser.get("/api/v1/portal/home").json()["client_name_en"].startswith("Delta Retail")
    identity = Identity.objects.get(email=address)
    assert identity.name == "Nour Adel"
    assert identity.check_password(body["password"])
    # used once
    assert problem_code(send(Client(), "POST", claim, body)) == "not_found"

    # someone who already has a login signs in and accepts instead
    known = make_identity(f"known-{uuid.uuid4().hex[:6]}@delta.example")
    refused = send(Client(), "POST", claim, {**body, "token": invite(known.email)})
    assert problem_code(refused) == "conflict.duplicate"
    assert refused.json()["errors"] == [{"field": "email", "code": "sign_in_instead"}]


def test_portal_people_are_managed_by_those_who_work_with_the_client(world: World) -> None:
    from tests.test_delivery import member

    path = f"/api/v1/companies/{world.client_id}/portal-users"
    assert problem_code(member(world).get(path)) == "policy.forbidden"


def test_the_client_hears_what_waits_for_them_in_their_language(world: World) -> None:
    _, membership_id = client_user(world)
    with tenant_context(world.organization_id):
        Identity.objects.filter(id=Membership.objects.get(id=membership_id).identity_id).update(locale="ar")
    mail.outbox.clear()
    dispatch_event({"id": str(uuid.uuid4()), "organization_id": str(world.organization_id),
                    "event_type": "delivery.client_review_requested", "occurred_at": clock.now().isoformat(),
                    "payload": {"company_id": str(world.client_id), "review_id": str(world.client_review_id),
                                "title": "Reel"}})  # fmt: skip
    [message] = mail.outbox
    assert "في انتظار موافقتك" in message.subject
    assert f"http://localhost:5174/approvals/deliverable/{world.client_review_id}" in str(message.body)


def test_the_brand_accent_is_made_readable() -> None:
    for chosen in ((255, 221, 0), (15, 118, 110), (91, 71, 214), (0, 0, 0), (255, 255, 255)):  # yellow, teal, ...
        light, dark = (accent.parse(tone) or (0, 0, 0) for tone in accent.tones(chosen))
        for background in (accent.WHITE, *accent.LIGHT_SURFACES):  # button text, and links on light surfaces
            assert accent.contrast(light, background) >= 4.5, (chosen, background)
        for background in (accent.INK, *accent.DARK_SURFACES):
            assert accent.contrast(dark, background) >= 4.5, (chosen, background)
    assert accent.parse("orange") is None


def test_the_agency_sets_its_portal_brand(world: World) -> None:
    staff = owner(world)
    saved = send(staff, "PUT", "/api/v1/portal-brand", {"accent": "#FFDD00"}).json()
    assert saved["accent"] == "#ffdd00"
    assert saved["accent_light"] != "#ffdd00"
    assert problem_code(send(staff, "PUT", "/api/v1/portal-brand", {"accent": "yellow"})) == "validation.invalid"
    client, _ = client_user(world)
    home = client.get("/api/v1/portal/home").json()
    assert (home["accent_light"], home["has_logo"]) == (saved["accent_light"], False)


def test_a_client_sets_the_language_of_its_messages(world: World) -> None:
    client, _ = client_user(world)
    assert send(client, "PUT", "/api/v1/me/locale", {"locale": "ar"}).json()["identity"]["locale"] == "ar"
