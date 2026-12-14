"""S1.12 part 2: the organization's export (FR-TEN-05; N-20, N-23).

Only the Owner, signed in within the last minutes, may ask for it or download it. The archive holds every record of
the organization and every file whose scan passed, machine-readable, without secrets and without another
organization's rows. Its link lives for minutes, the archive for a week; each step is audited."""

import io
import json
import uuid
import zipfile
from datetime import timedelta
from typing import Any

import httpx
import pytest
from django.test import Client

from contexts.files import storage
from contexts.lifecycle.application import archive, exports
from contexts.lifecycle.domain.export import KEEP_DAYS, archive_name, left_out
from contexts.lifecycle.models import Export
from kernel import clock
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, build_world, sign_in, sign_in_as
from tests.test_delivery import client_of, owner
from tests.test_files import PDF, upload

pytestmark = pytest.mark.django_db
TWENTY_MINUTES = 20 * 60


@pytest.fixture
def world() -> World:
    return build_world("Export")


def actions(world: World) -> list[str]:
    with tenant_context(world.organization_id):
        return list(
            AuditEvent.objects.filter(action__startswith="organization.export")
            .order_by("id")
            .values_list("action", flat=True)
        )


def exported(world: World, client: Client, capture: Any) -> tuple[dict[str, Any], zipfile.ZipFile]:
    with capture(execute=True):
        asked = client.post("/api/v1/organization/export")
    assert asked.status_code == 202, asked.content
    shown = {e["id"]: e for e in client.get("/api/v1/organization/exports").json()}[asked.json()["id"]]
    assert shown["status"] == "ready", shown
    link = client.post(f"/api/v1/organization/exports/{shown['id']}/download")
    assert link.status_code == 200, link.content
    served = httpx.get(link.json()["url"], timeout=30)
    assert served.status_code == 200
    assert "attachment" in served.headers["content-disposition"]
    return shown, zipfile.ZipFile(io.BytesIO(served.content))


def rows(zipped: zipfile.ZipFile, table: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in zipped.read(f"tables/{table}.jsonl").decode().splitlines()]


def test_N_20_only_the_owner_signed_in_recently_may_export(world: World) -> None:
    member = client_of(world, world.member_membership_id)
    assert member.post("/api/v1/organization/export").json()["code"] == "policy.forbidden"
    assert member.get("/api/v1/organization/exports").status_code == 403
    admin, _ = sign_in_as(world, "agency_admin")  # privileged, but the export is the Owner's alone
    assert admin.post("/api/v1/organization/export").status_code == 403

    stale = sign_in(Client(), world.owner, world.owner_membership_id, world.organization_id,
                    authenticated_ago=TWENTY_MINUTES)  # fmt: skip
    refused = stale.post("/api/v1/organization/export")
    assert (refused.status_code, refused.json()["code"]) == (403, "auth.step_up_required")
    assert actions(world) == []

    asked = owner(world).post("/api/v1/organization/export")
    assert (asked.status_code, asked.json()["status"]) == (202, "queued")
    assert actions(world) == ["organization.export.requested"]
    again = owner(world).post("/api/v1/organization/export")  # one at a time: the same export comes back
    assert again.json()["id"] == asked.json()["id"]
    assert actions(world) == ["organization.export.requested"]
    stale_download = stale.post(f"/api/v1/organization/exports/{asked.json()['id']}/download")
    assert stale_download.json()["code"] == "auth.step_up_required"


def test_the_archive_holds_every_record_and_file_and_no_secrets(
    world: World, django_capture_on_commit_callbacks: Any
) -> None:
    other = build_world("Elsewhere")
    client = owner(world)
    kept = upload(client, django_capture_on_commit_callbacks, "brief.pdf", "application/pdf", PDF)
    shown, zipped = exported(world, client, django_capture_on_commit_callbacks)
    manifest = json.loads(zipped.read("manifest.json"))

    assert manifest["organization"]["id"] == str(world.organization_id)
    assert manifest["format"] == 1
    tables = manifest["tables"]
    assert {"crm_company", "crm_contact", "delivery_project", "iam_membership", "kernel_auditevent",
            "files_file"} <= set(tables)  # fmt: skip
    assert not {"kernel_outboxevent", "kernel_idempotencykey", "kernel_processedevent", "lifecycle_export"} & set(
        tables
    )
    assert shown["counts"]["tables"] == len(tables)
    assert shown["counts"]["rows"] == sum(t["rows"] for t in tables.values())

    companies = rows(zipped, "crm_company")
    assert str(world.company_id) in {c["id"] for c in companies}
    assert all("organization_id" not in c for c in companies)
    everything = b"".join(zipped.read(n) for n in zipped.namelist() if n.startswith("tables/"))
    assert str(other.company_id).encode() not in everything  # row-level security: nothing of another organization
    assert str(other.organization_id).encode() not in everything

    invitations = rows(zipped, "iam_invitation")
    assert invitations
    assert all("token_hash" not in i for i in invitations)
    assert tables["iam_invitation"]["left_out"] == ["token_hash"]
    assert "link_hash" in tables["billing_invoice"]["left_out"]
    assert {"national_id_encrypted", "national_id_index", "passport_encrypted"} <= set(
        tables["people_employeeprofile"]["left_out"]
    )
    assert not any(left_out(c) for t in tables.values() for c in t["columns"])

    people = [json.loads(line) for line in zipped.read("people.jsonl").decode().splitlines()]
    assert world.owner.email in {p["email"] for p in people}
    assert manifest["people"] == len(people) == shown["counts"]["people"]

    files = {f["id"]: f for f in manifest["files"]}
    assert zipped.read(files[kept["id"]]["path"]) == PDF
    assert files[str(world.file_id)]["missing"] is True  # the world's file has a record but no stored object
    assert shown["counts"]["missing_files"] == 1
    for entry in [*manifest["entries"], *tables.values()]:
        assert len(zipped.read(entry["path"])) == entry["bytes"]
    with tenant_context(world.organization_id):
        export = Export.objects.get(id=shown["id"])
    assert export.filename == archive_name("Export", clock.now().date())
    assert actions(world) == [
        "organization.export.requested", "organization.export.ready", "organization.export.downloaded",
    ]  # fmt: skip


def test_the_archive_is_kept_a_week_then_deleted(world: World, django_capture_on_commit_callbacks: Any) -> None:
    client = owner(world)
    shown, _ = exported(world, client, django_capture_on_commit_callbacks)
    with tenant_context(world.organization_id):
        export = Export.objects.get(id=shown["id"])
        key = export.storage_key
        assert export.finished_at is not None
        assert export.expires_at == export.finished_at + timedelta(days=KEEP_DAYS)
        assert exports.expire(clock.now().date()) == 0
        assert storage.head(key) is not None
        Export.objects.filter(id=export.id).update(expires_at=clock.now() - timedelta(seconds=1))
    refused = client.post(f"/api/v1/organization/exports/{shown['id']}/download")
    assert (refused.status_code, refused.json()["code"]) == (409, "state.invalid_transition")
    with tenant_context(world.organization_id):
        assert exports.expire(clock.now().date()) == 1
        assert Export.objects.get(id=export.id).status == "expired"
    assert storage.head(key) is None
    assert actions(world)[-1] == "organization.export.deleted"
    assert client.post(f"/api/v1/organization/exports/{uuid.uuid4()}/download").status_code == 404


def test_a_failed_export_is_recorded_and_another_can_be_asked_for(
    world: World, django_capture_on_commit_callbacks: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> dict[str, Any]:
        raise RuntimeError("storage unreachable")

    monkeypatch.setattr(archive, "write", broken)
    client = owner(world)
    with django_capture_on_commit_callbacks(execute=True):
        first = client.post("/api/v1/organization/export").json()
    listed = client.get("/api/v1/organization/exports").json()
    assert (listed[0]["id"], listed[0]["status"]) == (first["id"], "failed")
    assert client.post(f"/api/v1/organization/exports/{first['id']}/download").status_code == 409
    assert "organization.export.failed" in actions(world)
    monkeypatch.undo()
    second = client.post("/api/v1/organization/export").json()
    assert second["id"] != first["id"]


def test_ST_DOS_02_at_most_one_export_an_hour(world: World, django_capture_on_commit_callbacks: Any) -> None:
    client = owner(world)
    with django_capture_on_commit_callbacks(execute=True):
        first = client.post("/api/v1/organization/export").json()
    assert client.get("/api/v1/organization/exports").json()[0]["status"] == "ready"
    soon = client.post("/api/v1/organization/export")
    assert (soon.status_code, soon.json()["code"]) == (429, "export.too_soon")
    assert soon.json()["available_at"] > first["requested_at"]
    later = clock.FrozenClock(clock.now() + exports.EVERY + timedelta(seconds=1))
    with clock.use_clock(later):
        again = client.post("/api/v1/organization/export")
    assert again.status_code == 202
    assert again.json()["id"] != first["id"]


def test_archive_names_and_secret_columns() -> None:
    day = clock.now().date()
    assert archive_name("Nile Creative!", day) == f"northstar-export-nile-creative-{day.isoformat()}.zip"
    assert archive_name("وكالة النيل", day) == f"northstar-export-organization-{day.isoformat()}.zip"
    assert all(map(left_out, ("token_hash", "passport_encrypted", "national_id_index")))
    assert not any(map(left_out, ("input_tokens", "sha256", "name_en_key")))
