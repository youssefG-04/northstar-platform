"""The export archive (S1.12 part 2; FR-TEN-05): every record and file of the organization, machine-readable.

    manifest.json            what is inside: tables, rows, columns, files, checksums
    README.txt               the layout, in English and Arabic
    organization.json        the organization
    people.jsonl             everyone with a membership: name, e-mail, language, type, status
    tables/<table>.jsonl     one JSON object per row, keyed by column, for every tenant table
    binary/<table>/<id>.<column>   binary values (issued invoice and credit-note PDFs); the row holds the path
    files/<file id>/<name>   the content of every file whose scan passed

Everything is read inside the organization's tenant context, so row-level security limits it to the organization.
Rows stream from the database and files from storage; nothing is held whole in memory.
"""

import hashlib
import json
import zipfile
from dataclasses import asdict
from datetime import datetime
from typing import IO, Any

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models

from contexts.files import services as files
from contexts.iam import directory
from kernel import clock
from kernel.models import TenantModel

from ..domain.export import FORMAT, SKIPPED_TABLES, left_out

ROWS_PER_FETCH = 2000
README = """Northstar organization export (format {format})

manifest.json lists what is inside, with the number of rows and a SHA-256 checksum for every entry.
organization.json is the organization; people.jsonl lists everyone with a membership.
tables/<table>.jsonl holds one JSON object per line for each row; ids are UUIDs and amounts are in minor units
(piastres, cents) with their currency. binary/ holds binary values such as issued invoice PDFs; the row gives the path.
files/<file id>/<name> holds every uploaded file whose malware scan passed.
Secrets are not exported: hashes of links and invitations, and encrypted identity numbers.

تصدير مؤسسة من نورثستار (الصيغة {format})

يسرد ملف manifest.json المحتوى، مع عدد الصفوف وبصمة SHA-256 لكل عنصر.
organization.json هو المؤسسة، وpeople.jsonl يسرد كل من له عضوية.
في tables/<table>.jsonl كائن JSON لكل صف في سطر مستقل؛ المعرّفات UUID والمبالغ بأصغر وحدة للعملة مع عملتها.
في binary/ القيم الثنائية مثل ملفات PDF للفواتير الصادرة، ويذكر الصف مسارها.
في files/<file id>/<name> كل ملف مرفوع اجتاز فحص البرمجيات الخبيثة.
لا تُصدَّر الأسرار: بصمات الروابط والدعوات، وأرقام الهوية المشفرة.
"""


class _Entry:
    """A zip entry written in pieces, counting its bytes and their checksum."""

    def __init__(self, archive: zipfile.ZipFile, name: str, *, stored: bool = False) -> None:
        info = zipfile.ZipInfo(name, date_time=clock.now().timetuple()[:6])
        info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
        self.name = name
        self.handle: IO[bytes] = archive.open(info, "w", force_zip64=True)
        self.sha = hashlib.sha256()
        self.size = 0

    def write(self, data: bytes) -> None:
        self.handle.write(data)
        self.sha.update(data)
        self.size += len(data)

    def close(self) -> dict[str, Any]:
        self.handle.close()
        return {"path": self.name, "bytes": self.size, "sha256": self.sha.hexdigest()}


def _line(row: dict[str, Any]) -> bytes:
    return (json.dumps(row, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True) + "\n").encode()


def _whole(archive: zipfile.ZipFile, name: str, data: bytes) -> dict[str, Any]:
    entry = _Entry(archive, name)
    entry.write(data)
    return entry.close()


def tenant_models() -> list[type[models.Model]]:
    found = [
        m
        for m in apps.get_models()
        if issubclass(m, TenantModel)
        and not m._meta.proxy
        and m.app_role_can_select
        and m._meta.db_table not in SKIPPED_TABLES
    ]
    return sorted(found, key=lambda m: m._meta.db_table)


def _table(archive: zipfile.ZipFile, model: type[models.Model]) -> dict[str, Any]:
    table = model._meta.db_table
    fields = [f for f in model._meta.concrete_fields if f.column != "organization_id"]
    kept = [f for f in fields if not left_out(f.column)]
    binary = [f for f in kept if isinstance(f, models.BinaryField)]
    rows = model._base_manager.order_by("pk").values_list(*(f.attname for f in kept))
    entry = _Entry(archive, f"tables/{table}.jsonl")
    count = 0
    for values in rows.iterator(chunk_size=ROWS_PER_FETCH):
        row = {f.column: value for f, value in zip(kept, values, strict=True)}
        for f in binary:  # written once this entry is closed: a zip has one open entry at a time
            if row[f.column] is not None:
                row[f.column] = f"binary/{table}/{row['id']}.{f.column}"
        entry.write(_line(row))
        count += 1
    shown = {
        **entry.close(),
        "rows": count,
        "columns": [f.column for f in kept],
        "left_out": [f.column for f in fields if left_out(f.column)],
    }
    shown["binary"] = [_binary(archive, model, table, f) for f in binary]
    return shown


def _binary(archive: zipfile.ZipFile, model: type[models.Model], table: str, field: "models.Field[Any, Any]") -> int:
    values = model._base_manager.filter(**{f"{field.attname}__isnull": False}).order_by("pk")
    written = 0
    for pk, data in values.values_list("pk", field.attname).iterator(chunk_size=50):
        entry = _Entry(archive, f"binary/{table}/{pk}.{field.column}", stored=True)
        entry.write(bytes(data))
        entry.close()
        written += 1
    return written


def _files(archive: zipfile.ZipFile) -> list[dict[str, Any]]:
    listed = []
    for stored in files.available_files():
        chunks = files.file_chunks(stored.id)
        if chunks is None:  # the record says available but storage lost it: say so instead of failing the export
            listed.append({"id": str(stored.id), "name": stored.name, "missing": True})
            continue
        entry = _Entry(archive, f"files/{stored.id}/{stored.name}", stored=True)
        for chunk in chunks:
            entry.write(chunk)
        listed.append({"id": str(stored.id), "name": stored.name, **entry.close()})
    return listed


def write(archive: zipfile.ZipFile, organization_id: object, generated_at: datetime) -> dict[str, Any]:
    """Fill the archive; return its manifest (also written into it, last)."""
    organization = apps.get_model("tenancy", "Organization").objects.get(id=organization_id)
    shown_org = {"id": organization.id, "name": organization.name, "created_at": organization.created_at}
    entries = [_whole(archive, "organization.json", json.dumps(shown_org, cls=DjangoJSONEncoder).encode())]
    people = directory.people()
    entries.append(_whole(archive, "people.jsonl", b"".join(_line(asdict(p)) for p in people)))
    tables = {m._meta.db_table: _table(archive, m) for m in tenant_models()}
    listed = _files(archive)
    entries.append(_whole(archive, "README.txt", README.format(format=FORMAT).encode()))
    manifest = {
        "format": FORMAT,
        "organization": shown_org,
        "generated_at": generated_at,
        "people": len(people),
        "entries": entries,
        "tables": tables,
        "files": listed,
    }
    archive.writestr("manifest.json", json.dumps(manifest, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2))
    return manifest
