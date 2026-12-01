"""ST-FILE-01..04 (SECURITY_TEST_PLAN; THREAT_MODEL TM-15) against real services: S3 (SeaweedFS) and ClamAV.

Flow under test, exactly as the browser does it: API upload intent -> multipart POST straight to S3 with the signed
policy -> API complete -> scan job (inline in tests) -> status; downloads through the API's signed redirect.
"""

import io
import time
import uuid
import zipfile
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from django.test import Client

from contexts.files.models import File
from kernel.tenancy import tenant_context
from tests.support import World, build_world, sign_in_as

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
# The EICAR antivirus test file: harmless by design, detected by every scanner. Assembled at runtime.
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def intent(client: Client, name: str, content_type: str, size: int) -> Any:
    return client.post(
        "/api/v1/files/upload-intents",
        {"name": name, "content_type": content_type, "size": size},
        content_type="application/json",
    )


def upload(
    client: Client, capture: Any, name: str, content_type: str, data: bytes, declared: int | None = None
) -> dict[str, Any]:
    """Returns the file's API representation after the scan job ran."""
    created = intent(client, name, content_type, declared or len(data))
    assert created.status_code == 201, created.content
    body = created.json()
    target = body["upload"]
    stored = httpx.post(target["url"], data=target["fields"], files={"file": (name, data, content_type)}, timeout=15)
    assert stored.status_code in (200, 201, 204), stored.text
    with capture(execute=True):
        done = client.post(f"/api/v1/files/{body['file_id']}/complete")
    assert done.status_code == 202, done.content
    result: dict[str, Any] = client.get(f"/api/v1/files/{body['file_id']}").json()
    return result


@pytest.fixture
def owner(django_capture_on_commit_callbacks: Any) -> tuple[World, Client, Any]:
    world = build_world("Files")
    client, _ = sign_in_as(world, "owner")
    return world, client, django_capture_on_commit_callbacks


# ST-FILE-01 ---------------------------------------------------------------------------------------------------------


def test_ST_FILE_01_clean_pdf_becomes_available(owner: tuple[World, Client, Any]) -> None:
    _, client, capture = owner
    file = upload(client, capture, "brief.pdf", "application/pdf", PDF)
    assert (file["status"], file["content_type"], file["size"]) == ("available", "application/pdf", len(PDF))


def test_ST_FILE_01_eicar_is_quarantined_and_never_downloadable(owner: tuple[World, Client, Any]) -> None:
    _, client, capture = owner
    file = upload(client, capture, "notes.txt", "text/plain", EICAR)
    assert (file["status"], file["reason"]) == ("quarantined", "files.malware")
    response = client.get(f"/api/v1/files/{file['id']}/download")
    assert response.status_code == 409


@pytest.mark.parametrize(
    ("name", "content_type", "data", "reason"),
    [
        ("report.pdf", "application/pdf", PNG, "files.type_mismatch"),  # a PNG named .pdf
        ("invoice.pdf", "application/pdf", b"MZ\x90\x00" + b"\x00" * 200, "files.type_mismatch"),  # an executable
        (
            "logo.png",
            "image/png",
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            "files.type_mismatch",
        ),
        (
            "polyglot.pdf",
            "application/pdf",
            b"%PDF-1.4\n<html><script>alert(document.cookie)</script></html>\n%%EOF",
            "files.polyglot",
        ),
    ],
)
def test_ST_FILE_01_disguised_and_polyglot_files_are_rejected(
    owner: tuple[World, Client, Any], name: str, content_type: str, data: bytes, reason: str
) -> None:
    _, client, capture = owner
    file = upload(client, capture, name, content_type, data)
    assert (file["status"], file["reason"]) == ("rejected", reason)


@pytest.mark.parametrize(
    ("name", "content_type"),
    [
        ("drawing.svg", "image/svg+xml"),
        ("page.html", "text/html"),
        ("setup.exe", "application/octet-stream"),
        ("brief.pdf", "text/html"),
    ],
)
def test_ST_FILE_01_disallowed_types_are_refused_before_upload(
    owner: tuple[World, Client, Any], name: str, content_type: str
) -> None:
    _, client, _ = owner
    response = intent(client, name, content_type, 100)
    assert response.status_code == 422
    assert response.json()["errors"][0]["code"] == "files.type_not_allowed"


# ST-FILE-02 ---------------------------------------------------------------------------------------------------------


def test_ST_FILE_02_size_above_the_limit_is_refused_at_intent(owner: tuple[World, Client, Any], settings: Any) -> None:
    _, client, _ = owner
    response = intent(client, "big.pdf", "application/pdf", settings.NS_FILE_MAX_BYTES + 1)
    assert (response.status_code, response.json()["errors"][0]["code"]) == (422, "files.too_large")


def test_ST_FILE_02_storage_refuses_more_bytes_than_declared(owner: tuple[World, Client, Any]) -> None:
    _, client, _ = owner
    target = intent(client, "brief.pdf", "application/pdf", 100).json()["upload"]
    too_big = httpx.post(
        target["url"], data=target["fields"], files={"file": ("brief.pdf", PDF * 10, "application/pdf")}, timeout=15
    )
    assert too_big.status_code == 400  # the signed policy's content-length-range


def test_ST_FILE_02_decompression_bomb_is_rejected(owner: tuple[World, Client, Any]) -> None:
    _, client, capture = owner
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("zeros.bin", b"\x00" * (40 * 1024 * 1024))  # 40 MB that compresses to ~40 KB
    file = upload(client, capture, "assets.zip", "application/zip", buffer.getvalue())
    assert (file["status"], file["reason"]) == ("rejected", "files.archive_ratio")


# ST-FILE-03 ---------------------------------------------------------------------------------------------------------


def test_ST_FILE_03_only_readers_get_a_url_and_it_lives_at_most_five_minutes(
    owner: tuple[World, Client, Any], settings: Any
) -> None:
    world, client, capture = owner
    file = upload(client, capture, "brief.pdf", "application/pdf", PDF)
    settings.NS_FILE_DOWNLOAD_SECONDS = 3600  # misconfiguration is capped in code
    redirect = client.get(f"/api/v1/files/{file['id']}/download")
    assert redirect.status_code == 302
    assert parse_qs(urlparse(redirect["Location"]).query)["X-Amz-Expires"] == ["300"]
    assert httpx.get(redirect["Location"], timeout=15).content == PDF
    colleague, _ = sign_in_as(world, "agency_admin")  # same organization, but "personal" files are the uploader's
    assert colleague.get(f"/api/v1/files/{file['id']}/download").status_code == 404
    assert colleague.get(f"/api/v1/files/{file['id']}").status_code == 404


def test_ST_FILE_03_expired_or_tampered_urls_fail(owner: tuple[World, Client, Any], settings: Any) -> None:
    _, client, capture = owner
    file = upload(client, capture, "brief.pdf", "application/pdf", PDF)
    settings.NS_FILE_DOWNLOAD_SECONDS = 1
    url = client.get(f"/api/v1/files/{file['id']}/download")["Location"]
    assert httpx.get(url[:-6] + "000000", timeout=15).status_code == 403  # tampered signature
    deadline = time.monotonic() + 10
    status = 200
    while status == 200 and time.monotonic() < deadline:
        status = httpx.get(url, timeout=15).status_code
    assert status == 403  # expired


def test_ST_FILE_03_other_tenants_cannot_reach_a_file(owner: tuple[World, Client, Any]) -> None:
    world, client, capture = owner
    file = upload(client, capture, "brief.pdf", "application/pdf", PDF)
    other = build_world("Other")
    stranger, _ = sign_in_as(other, "owner")
    for path in (f"/api/v1/files/{file['id']}", f"/api/v1/files/{file['id']}/download"):
        assert stranger.get(path).status_code == 404
    with tenant_context(world.organization_id):
        key = File.objects.get(id=file["id"]).storage_key
    assert key.startswith(f"org/{world.organization_id}/personal/")


# ST-FILE-04 ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "content_type", "data", "served_as"),
    [
        ("brief.pdf", "application/pdf", PDF, "application/pdf"),
        ("notes.txt", "text/plain", b"<b>plain text</b>", "application/octet-stream"),  # untrusted: never rendered
        ("data.csv", "text/csv", b"a,b\n1,2\n", "application/octet-stream"),
    ],
)
def test_ST_FILE_04_downloads_are_attachments_and_untrusted_types_are_octet_stream(
    owner: tuple[World, Client, Any], name: str, content_type: str, data: bytes, served_as: str
) -> None:
    _, client, capture = owner
    file = upload(client, capture, name, content_type, data)
    redirect = client.get(f"/api/v1/files/{file['id']}/download")
    assert redirect["X-Content-Type-Options"] == "nosniff"
    assert redirect["Cache-Control"] == "no-store"
    served = httpx.get(redirect["Location"], timeout=15)
    assert served.headers["content-type"].startswith(served_as)
    assert served.headers["content-disposition"].startswith("attachment;")


# Scanner availability -----------------------------------------------------------------------------------------------


def test_scanner_outage_never_makes_a_file_available(owner: tuple[World, Client, Any], settings: Any) -> None:
    from celery.exceptions import Retry

    world, client, capture = owner
    settings.NS_CLAMAV_PORT = 1  # nothing listens there
    created = intent(client, "brief.pdf", "application/pdf", len(PDF)).json()
    httpx.post(
        created["upload"]["url"],
        data=created["upload"]["fields"],
        files={"file": ("brief.pdf", PDF, "application/pdf")},
        timeout=15,
    )
    with pytest.raises(Retry), capture(execute=True):
        client.post(f"/api/v1/files/{created['file_id']}/complete")
    with tenant_context(world.organization_id):
        assert File.objects.get(id=uuid.UUID(created["file_id"])).status == File.Status.SCANNING
