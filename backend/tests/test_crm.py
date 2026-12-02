"""S0.8 proof slice: companies and contacts through the API, on PostgreSQL with row-level security.

Rules: L-1 (contacts part: duplicate e-mail or phone rejected, existing record referenced), N-22 (imports are
all-or-nothing with per-row errors), and the CRM scopes of USER_ROLES §6 (O, T, C, P, R:A).
"""

import json
import uuid
from typing import Any

import pytest
from django.test import Client

from contexts.crm.models import Company, Contact
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from kernel.testing import query_budget
from tests.support import World, build_world, problem_code, sign_in_as

pytestmark = pytest.mark.django_db


def post(client: Client, path: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    return client.post(path, json.dumps(body), content_type="application/json", headers=headers)


def patch(client: Client, path: str, body: dict[str, Any], version: int | None) -> Any:
    headers = {"If-Match": f'"{version}"'} if version is not None else {}
    return client.patch(path, json.dumps(body), content_type="application/json", headers=headers)


def new_company(client: Client, en: str, **fields: Any) -> Any:
    return post(client, "/api/v1/companies", {"name": {"en": en}, **fields})


@pytest.fixture
def world() -> World:
    return build_world("CRM")


@pytest.fixture
def owner(world: World) -> Client:
    client, _ = sign_in_as(world, "owner")
    return client


# companies ---------------------------------------------------------------------------------------------------------


def test_create_read_and_list_a_company_in_both_languages(owner: Client) -> None:
    created = post(
        owner,
        "/api/v1/companies",
        {"name": {"en": "Pyramid Media", "ar": "الهرم للإعلام"}, "lifecycle": "client", "website": "pyramid.example"},
    )
    assert created.status_code == 201, created.content
    body = created.json()
    assert created["Location"] == f"/api/v1/companies/{body['id']}"
    assert created["ETag"] == '"1"'
    assert body["name"] == {"en": "Pyramid Media", "ar": "الهرم للإعلام"}
    assert (body["website"], body["domain"]) == ("https://pyramid.example", "pyramid.example")
    assert body["can_edit"] is True
    assert body["owner"]["email"]
    read = owner.get(f"/api/v1/companies/{body['id']}")
    assert read.status_code == 200
    assert read["ETag"] == '"1"'
    listed = owner.get("/api/v1/companies").json()["items"]
    assert body["id"] in [c["id"] for c in listed]


@pytest.mark.parametrize(
    ("existing", "attempt", "field"),
    [
        ({"name": {"en": "Delta Studio LLC"}}, {"name": {"en": "delta  studio"}}, "name_en"),
        ({"name": {"ar": "شركة دلتا"}}, {"name": {"ar": "دلتا"}}, "name_ar"),
        (
            {"name": {"en": "A"}, "website": "https://www.delta.example"},
            {"name": {"en": "B"}, "website": "delta.example/x"},
            "website",
        ),
        ({"name": {"en": "A"}, "tax_id": "123-456-789"}, {"name": {"en": "B"}, "tax_id": "123456789"}, "tax_id"),
    ],
)  # fmt: skip
def test_duplicate_companies_are_rejected_and_the_existing_one_is_named(
    owner: Client, existing: dict[str, Any], attempt: dict[str, Any], field: str
) -> None:
    first = post(owner, "/api/v1/companies", existing)
    assert first.status_code == 201, first.content
    second = post(owner, "/api/v1/companies", attempt)
    assert (second.status_code, problem_code(second)) == (409, "conflict.duplicate")
    assert second.json()["duplicates"] == [{"field": field, "id": first.json()["id"]}]


def test_company_validation_errors_use_stable_codes(owner: Client) -> None:
    response = post(owner, "/api/v1/companies", {"name": {}, "website": "javascript:alert(1)", "email": "x"})
    assert problem_code(response) == "validation.invalid"
    assert {(e["field"], e["code"]) for e in response.json()["errors"]} == {
        ("name_en", "name_required"),
        ("website", "invalid_url"),
        ("email", "invalid_email"),
    }


def test_concurrent_edits_need_the_current_version(owner: Client, world: World) -> None:
    path = f"/api/v1/companies/{world.company_id}"
    missing = patch(owner, path, {"industry": "Food"}, None)
    assert (missing.status_code, problem_code(missing)) == (428, "conflict.precondition_required")
    done = patch(owner, path, {"industry": "Food", "name": {"ar": "النيل"}}, 1)
    assert done.status_code == 200, done.content
    assert done["ETag"] == '"2"'
    assert done.json()["industry"] == "Food"
    assert done.json()["name"]["ar"] == "النيل"
    stale = patch(owner, path, {"industry": "Media"}, 1)
    assert (stale.status_code, problem_code(stale), stale.json()["current_version"]) == (
        412,
        "conflict.version_mismatch",
        2,
    )
    unchanged = patch(owner, path, {"industry": "Food"}, 2)
    assert unchanged["ETag"] == '"2"'  # no change, no new version


def test_changes_are_audited_with_their_difference(owner: Client, world: World) -> None:
    patch(owner, f"/api/v1/companies/{world.company_id}", {"lifecycle": "client"}, 1)
    with tenant_context(world.organization_id):
        event = AuditEvent.objects.filter(action="crm.company.updated", target_id=str(world.company_id)).get()
    assert event.changes == {"lifecycle": ["prospect", "client"]}
    assert event.actor_id == world.owner.id


# scopes (USER_ROLES §6) ------------------------------------------------------------------------------------------


def test_sales_rep_sees_and_manages_only_own_companies(world: World) -> None:
    rep, rep_id = sign_in_as(world, "sales_rep")
    mine = new_company(rep, "Rep Co").json()
    assert mine["owner"]["id"] == str(rep_id)
    assert [c["id"] for c in rep.get("/api/v1/companies").json()["items"]] == [mine["id"]]
    assert rep.get(f"/api/v1/companies/{world.company_id}").status_code == 404  # not disclosed
    assert patch(rep, f"/api/v1/companies/{world.company_id}", {"industry": "x"}, 1).status_code == 404


def test_L_2_a_rep_cannot_hand_a_company_outside_their_scope(world: World) -> None:
    rep, _ = sign_in_as(world, "sales_rep")
    given = new_company(rep, "Given Away", owner_id=str(world.owner_membership_id))
    assert (given.status_code, problem_code(given)) == (403, "policy.forbidden")
    mine = new_company(rep, "Kept").json()
    moved = patch(rep, f"/api/v1/companies/{mine['id']}", {"owner_id": str(world.owner_membership_id)}, 1)
    assert (moved.status_code, problem_code(moved)) == (403, "policy.forbidden")
    with tenant_context(world.organization_id):
        assert not Company.objects.filter(name_en="Given Away").exists()  # rolled back with the request
        assert Company.objects.get(id=mine["id"]).owner_id != world.owner_membership_id


def test_account_manager_works_on_assigned_accounts(world: World, owner: Client) -> None:
    manager, manager_id = sign_in_as(world, "account_manager")
    assigned = new_company(owner, "Assigned Co", account_manager_id=str(manager_id)).json()
    assert [c["id"] for c in manager.get("/api/v1/companies").json()["items"]] == [assigned["id"]]
    assert patch(manager, f"/api/v1/companies/{assigned['id']}", {"industry": "Retail"}, 1).status_code == 200
    own = new_company(manager, "Self-made Co").json()
    assert own["account_manager"]["id"] == str(manager_id)  # stays in the account manager's scope


def test_read_only_roles_read_everything_and_change_nothing(world: World) -> None:
    executive, _ = sign_in_as(world, "executive")
    assert executive.get(f"/api/v1/companies/{world.company_id}").json()["can_edit"] is False
    response = patch(executive, f"/api/v1/companies/{world.company_id}", {"industry": "x"}, 1)
    assert (response.status_code, problem_code(response)) == (403, "policy.forbidden")


def test_project_scope_matches_nothing_until_projects_exist(world: World) -> None:
    manager, _ = sign_in_as(world, "project_manager")
    assert manager.get("/api/v1/companies").json()["items"] == []
    assert manager.get(f"/api/v1/companies/{world.company_id}").status_code == 404


def test_roles_without_the_capability_are_refused(world: World) -> None:
    member, _ = sign_in_as(world, "team_member")
    assert problem_code(member.get("/api/v1/companies")) == "policy.forbidden"
    assert problem_code(member.get("/api/v1/companies/export")) == "policy.forbidden"


def test_list_query_count_does_not_grow_with_the_page(owner: Client, world: World) -> None:
    for i in range(30):
        new_company(owner, f"Budget {i}", account_manager_id=str(world.co_owner_membership_id))
    owner.get("/api/v1/companies?limit=2")  # warm caches (actor, session)
    with query_budget(12) as small:
        owner.get("/api/v1/companies?limit=2")
    with query_budget(12) as large:
        owner.get("/api/v1/companies?limit=30")
    assert len(large.captured_queries) == len(small.captured_queries)


# search (ADR-0016) -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("query", ["النيل للاغذيه", "نيل", "NILE FOODS", "salma", "٠١٠٠"])
def test_search_ignores_case_letter_forms_and_digit_systems(owner: Client, world: World, query: str) -> None:
    company = post(
        owner,
        "/api/v1/companies",
        {"name": {"en": "Nile Foods Group", "ar": "مجموعة النيل للأغذية"}, "phone": "0100 222 3333"},
    ).json()
    post(owner, "/api/v1/contacts", {"company_id": company["id"], "name": "Salma Hassan", "phone": "0100 999 8888"})
    companies = [c["id"] for c in owner.get("/api/v1/companies", {"q": query}).json()["items"]]
    contacts = [c["name"] for c in owner.get("/api/v1/contacts", {"q": query}).json()["items"]]
    assert company["id"] in companies or "Salma Hassan" in contacts


# contacts and L-1 ------------------------------------------------------------------------------------------------


def test_L_1_contact_with_an_existing_email_in_any_case_is_rejected_and_the_existing_one_referenced(
    owner: Client, world: World
) -> None:
    first = post(
        owner, "/api/v1/contacts", {"company_id": str(world.company_id), "name": "Omar", "email": "omar@x.example"}
    )
    again = post(
        owner, "/api/v1/contacts", {"company_id": str(world.company_id), "name": "O.", "email": "OMAR@X.Example"}
    )
    assert (again.status_code, problem_code(again)) == (409, "conflict.duplicate")
    assert again.json()["duplicates"] == [{"field": "email", "id": first.json()["id"]}]  # fmt: skip


def test_L_1_contact_with_an_existing_phone_in_another_format_is_rejected(owner: Client, world: World) -> None:
    post(owner, "/api/v1/contacts", {"company_id": str(world.company_id), "name": "Mona", "phone": "+20 100 555 6666"})
    again = post(
        owner, "/api/v1/contacts", {"company_id": str(world.company_id), "name": "M", "phone": "0020-1005556666"}
    )
    assert problem_code(again) == "conflict.duplicate"
    assert [d["field"] for d in again.json()["duplicates"]] == ["phone"]


def test_L_1_the_existing_contact_is_not_named_to_someone_who_cannot_read_it(world: World) -> None:
    rep, _ = sign_in_as(world, "sales_rep")
    company = new_company(rep, "Rep Account").json()
    with tenant_context(world.organization_id):
        hidden = Contact.objects.get(id=world.contact_id)
    again = post(rep, "/api/v1/contacts", {"company_id": company["id"], "name": "Copy", "email": hidden.email})
    assert problem_code(again) == "conflict.duplicate"
    assert again.json()["duplicates"] == [{"field": "email"}]  # no id: the record is outside the rep's scope
    assert str(world.contact_id) not in again.content.decode()


def test_contacts_follow_their_company_scope(world: World) -> None:
    rep, _ = sign_in_as(world, "sales_rep")
    assert rep.get(f"/api/v1/contacts/{world.contact_id}").status_code == 404
    refused = post(rep, "/api/v1/contacts", {"company_id": str(world.company_id), "name": "Sneaky"})
    assert refused.status_code == 404
    mine = new_company(rep, "Rep Two").json()
    created = post(rep, "/api/v1/contacts", {"company_id": mine["id"], "name": "Hana"}).json()
    moved = patch(rep, f"/api/v1/contacts/{created['id']}", {"company_id": str(world.company_id)}, 1)
    assert moved.status_code == 404  # moving needs both companies in scope


# import (N-22) ---------------------------------------------------------------------------------------------------


def _companies_csv(count: int, bad_row: int | None = None) -> str:
    lines = ["name_en,website,email"]
    for i in range(count):
        row = i + 2  # spreadsheet row
        email = "not-an-email" if row == bad_row else f"hello{i}@import{i}.example"
        lines.append(f"Import Co {i},import{i}.example,{email}")
    return "\n".join(lines) + "\n"


def _import(client: Client, entity: str, text: str, mode: str, key: str | None = None) -> Any:
    headers = {"Idempotency-Key": key} if key else {}
    return post(client, f"/api/v1/{entity}/import", {"csv": text, "mode": mode}, headers)


def test_N_22_one_invalid_row_saves_nothing_and_names_the_row(owner: Client, world: World) -> None:
    text = _companies_csv(100, bad_row=57)
    checked = _import(owner, "companies", text, "validate").json()
    assert (checked["rows"], checked["committed"]) == (100, False)
    assert checked["errors"] == [{"row": 57, "field": "email", "code": "invalid_email"}]
    refused = _import(owner, "companies", text, "commit", key=str(uuid.uuid4()))
    assert (refused.status_code, problem_code(refused)) == (422, "validation.invalid")
    assert refused.json()["errors"] == [{"row": "57", "field": "email", "code": "invalid_email"}]
    with tenant_context(world.organization_id):
        assert not Company.objects.filter(name_en__startswith="Import Co").exists()


def test_N_22_a_valid_file_imports_every_row_once(owner: Client, world: World) -> None:
    text, key = _companies_csv(100), str(uuid.uuid4())
    checked = _import(owner, "companies", text, "validate").json()
    assert checked["errors"] == []
    assert checked["created"] == 0
    with tenant_context(world.organization_id):
        assert not Company.objects.filter(name_en__startswith="Import Co").exists()  # validation saves nothing
    done = _import(owner, "companies", text, "commit", key=key)
    assert done.status_code == 201
    assert done.json()["created"] == 100
    replay = _import(owner, "companies", text, "commit", key=key)
    assert replay.status_code == 201
    assert replay.json() == done.json()  # same key: same answer, no second import
    with tenant_context(world.organization_id):
        assert Company.objects.filter(name_en__startswith="Import Co").count() == 100
        assert AuditEvent.objects.filter(action="crm.companies.imported").count() == 1


def test_N_22_duplicates_within_the_file_and_with_existing_records_are_row_errors(owner: Client, world: World) -> None:
    with tenant_context(world.organization_id):
        existing = Company.objects.get(id=world.company_id).name_en
    text = f"name_en,tax_id\nFresh,111\n{existing},222\nFresh Two,111\n"
    report = _import(owner, "companies", text, "validate").json()
    assert report["errors"] == [
        {"row": 3, "field": "name_en", "code": "duplicate"},
        {"row": 4, "field": "tax_id", "code": "duplicate_in_file"},
    ]


def test_N_22_imported_records_must_stay_in_the_importers_scope(world: World) -> None:
    rep, _ = sign_in_as(world, "sales_rep")
    text = f"name_en,owner_email\nMine,\nTheirs,{world.owner.email}\n"
    report = _import(rep, "companies", text, "validate").json()
    assert report["errors"] == [{"row": 3, "field": "owner_email", "code": "out_of_scope"}]


def test_contacts_import_resolves_companies_by_name_in_either_language(owner: Client, world: World) -> None:
    with tenant_context(world.organization_id):
        company = Company.objects.get(id=world.company_id)
    text = (
        "الشركة,الاسم,البريد الإلكتروني,قناة التواصل المفضلة\n"
        f"{company.name_ar},منى,mona@import.example,البريد الإلكتروني\n"
        f"{company.name_en.upper()},Karim,,\n"
        "Unknown Co,Nobody,,\n"
    )
    report = _import(owner, "contacts", text, "validate").json()
    assert report["errors"] == [{"row": 4, "field": "company", "code": "unknown_company"}]
    fixed = text.rsplit("Unknown Co", 1)[0]
    done = _import(owner, "contacts", fixed, "commit", key=str(uuid.uuid4())).json()
    assert done["created"] == 2
    with tenant_context(world.organization_id):
        mona = Contact.objects.get(email="mona@import.example")
    assert (mona.company_id, mona.preferred_channel) == (world.company_id, "email")


def test_the_import_template_is_what_the_importer_reads(owner: Client) -> None:
    template = owner.get("/api/v1/crm/import-template?entity=contacts&lang=ar")
    assert template["Content-Disposition"].startswith('attachment; filename="contacts-template-')
    text = template.content.decode()
    assert text.startswith("\ufeffالشركة,الاسم")
    report = _import(owner, "contacts", text + "Unknown,Someone\r\n", "validate").json()
    assert report["ignored_columns"] == []
    assert report["errors"] == [{"row": 2, "field": "company", "code": "unknown_company"}]


def test_commit_needs_an_idempotency_key(owner: Client) -> None:
    response = _import(owner, "companies", _companies_csv(1), "commit")
    assert (response.status_code, problem_code(response)) == (428, "idempotency.key_required")


# export ----------------------------------------------------------------------------------------------------------


def test_export_is_scoped_safe_for_spreadsheets_audited_and_imports_back(world: World, owner: Client) -> None:
    new_company(owner, "Formula Co", notes='=HYPERLINK("http://evil.example")', phone="+20 100 777 8888")
    exported = owner.get("/api/v1/companies/export?lang=ar")
    assert exported.status_code == 200
    assert exported["Content-Type"] == "text/csv; charset=utf-8"
    assert exported["Content-Disposition"].startswith('attachment; filename="companies-')
    text = exported.content.decode()
    assert text.startswith("﻿الاسم (إنجليزي)")
    assert "'=HYPERLINK" in text
    assert "'+20 100 777 8888" in text
    rep, _ = sign_in_as(world, "sales_rep")
    new_company(rep, "Rep Only")
    rep_text = rep.get("/api/v1/companies/export").content.decode()
    assert "Rep Only" in rep_text
    assert "Formula Co" not in rep_text  # scope applies to exports
    with tenant_context(world.organization_id):
        assert AuditEvent.objects.filter(action="crm.companies.exported").count() == 2

    other = build_world("CRM copy")
    other_owner, _ = sign_in_as(other, "owner")
    text = text.replace(world.owner.email, other.owner.email)  # owners are people of the other organization
    copied = _import(other_owner, "companies", text, "commit", key=str(uuid.uuid4()))
    assert copied.status_code == 201, copied.content
    with tenant_context(other.organization_id):
        formula = Company.objects.get(name_en="Formula Co")
    assert (formula.notes, formula.phone) == ('=HYPERLINK("http://evil.example")', "+20 100 777 8888")
