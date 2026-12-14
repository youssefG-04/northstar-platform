"""The restore drill on this Mac (G-REL-5; RELIABILITY_AND_DR_PLAN §6; ADR-0043, ADR-0056).

A database is backed up, restored beside the original (never over it), and the copy is reconciled with the original:
every table's rows (count and content checksum), the schema (constraints, indexes, functions, triggers, sequences,
owners), row-level security (each table's flags and every policy) and the app role's grants. Then the app role is
checked to see one organization's rows only, and nothing without an organization. The files the database refers to
are copied to disk with their checksums, checked against the store, and put back where they are missing.

The functions take a DB-API cursor, so the tests run them on the test database through Django's connections and the
`restore_drill` command on any local database through psycopg.
"""

import hashlib
import json
import re
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError
from django.conf import settings

Facts = dict[str, Any]
COMPOSE = ["docker", "compose", "-f", str(settings.BASE_DIR.parent / "infra" / "docker-compose.yml")]
RESTORE = ["-U", "postgres", "--no-owner", "--role=ns_owner"]  # as `make db-restore`: everything owned by ns_owner


def dump(database: str, path: Path) -> None:
    """`pg_dump` of a local database, as `make db-backup` takes it; the caller has checked the name exists."""
    with path.open("wb") as out:
        subprocess.run(  # noqa: S603  # fixed arguments and a database name from pg_database
            [*COMPOSE, "exec", "-T", "postgres", "pg_dump", "-U", "postgres", "-Fc", database], stdout=out, check=True
        )


def restore(path: Path, database: str) -> subprocess.CompletedProcess[str]:
    """`pg_restore` into an empty database; what it printed is the caller's to judge."""
    with path.open("rb") as backup:
        return subprocess.run(  # noqa: S603  # fixed arguments
            [*COMPOSE, "exec", "-T", "postgres", "pg_restore", *RESTORE, "-d", database],
            stdin=backup,
            capture_output=True,
            text=True,
            check=False,
        )


# Each fact is a query whose rows are compared as a set; `rows` is filled in per table by `facts`.
SCHEMA = {
    "tables": "SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace "
    "AND c.relkind IN ('r', 'p')",
    "owners": "SELECT relname, relkind::text, relowner::regrole::text FROM pg_class "
    "WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p', 'v', 'm', 'S')",
    "row level security": "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
    "WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p')",
    "policies": "SELECT tablename, policyname, permissive, roles::text, cmd, coalesce(qual, ''), "
    "coalesce(with_check, '') FROM pg_policies WHERE schemaname = 'public'",
    "grants": "SELECT grantee, table_name, privilege_type FROM information_schema.role_table_grants "
    "WHERE table_schema = 'public'",
    "schema usage": "SELECT r.rolname, has_schema_privilege(r.rolname, 'public', 'USAGE') FROM pg_roles r "
    "WHERE r.rolname LIKE 'ns\\_%'",
    "default privileges": "SELECT defaclrole::regrole::text, defaclobjtype::text, defaclacl::text FROM pg_default_acl",
    "constraints": "SELECT conrelid::regclass::text, conname, contype::text, convalidated, pg_get_constraintdef(oid) "
    "FROM pg_constraint WHERE connamespace = 'public'::regnamespace",
    "indexes": "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'",
    "functions": "SELECT proname, md5(pg_get_functiondef(oid)) FROM pg_proc "
    "WHERE pronamespace = 'public'::regnamespace AND prokind IN ('f', 'p')",
    "triggers": "SELECT tgrelid::regclass::text, tgname, pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal",
    "sequences": "SELECT sequencename, last_value FROM pg_sequences WHERE schemaname = 'public'",
    "extensions": "SELECT extname, extversion FROM pg_extension",
}


# Definitions PostgreSQL prints again from the parsed expression: a restore parses the dump's text anew, and the same
# expression can come back with its casts and brackets placed differently, e.g. ANY ((ARRAY['a'::varchar])::text[])
# and ANY (ARRAY[('a'::varchar)::text]). They are compared without casts, brackets and spaces.
REPRINTED = {"constraints", "indexes", "policies", "triggers"}
CAST = re.compile(r"::[a-z ]+(?:\[\])?")


def _plain(definition: str) -> str:
    return re.sub(r"[()\s]", "", CAST.sub("", definition))


def _rows(cursor: Any, query: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
    cursor.execute(query, params or None)  # no parameters: a % in the query is literal
    return [tuple(row) for row in cursor.fetchall()]


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def facts(cursor: Any) -> Facts:
    """What a restore must keep, read as the owner (who bypasses row-level security)."""
    found: Facts = {}
    for name, query in SCHEMA.items():
        rows = _rows(cursor, query)
        if name in REPRINTED:
            rows = [tuple(_plain(v) if isinstance(v, str) else v for v in row) for row in rows]
        found[name] = sorted(map(repr, rows))
    found["rows"] = {}
    for (table,) in _rows(cursor, SCHEMA["tables"]):
        # count and an order-free checksum of every row's text
        count, checksum = _rows(
            cursor,
            f"SELECT count(*), coalesce(sum(hashtextextended(t::text, 0)), 0)::text FROM public.{_quote(table)} t",  # noqa: S608  # nosemgrep  # a table name from the catalogue, quoted
        )[0]
        found["rows"][table] = [int(count), str(checksum)]
    return found


def compare(original: Facts, restored: Facts, limit: int = 5) -> list[str]:
    """The differences between two databases' facts, as sentences; none when the restore kept everything."""
    differences: list[str] = []
    for name in sorted(set(original) | set(restored)):
        before, after = original.get(name), restored.get(name)
        if before == after:
            continue
        if isinstance(before, dict) and isinstance(after, dict):
            changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            differences.extend(
                f"{name}: {k}: {before.get(k, 'missing')} -> {after.get(k, 'missing')}" for k in changed[:limit]
            )
            if len(changed) > limit:
                differences.append(f"{name}: {len(changed) - limit} more")
            continue
        lost = sorted(set(before or []) - set(after or []))
        added = sorted(set(after or []) - set(before or []))
        differences.extend(f"{name}: missing {item}" for item in lost[:limit])
        differences.extend(f"{name}: extra {item}" for item in added[:limit])
        if len(lost) + len(added) > 2 * limit:
            differences.append(f"{name}: {len(lost)} missing and {len(added)} extra in all")
    return differences


def tenant_tables(cursor: Any) -> list[str]:
    """Tables under row-level security that carry an organization id."""
    return [
        table
        for (table,) in _rows(
            cursor,
            "SELECT c.relname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid "
            "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p') AND c.relrowsecurity "
            "AND a.attname = 'organization_id' AND NOT a.attisdropped ORDER BY 1",
        )
    ]


def isolation(app: Any, tables: Iterable[str], organizations: Sequence[str]) -> tuple[list[str], int]:
    """As the app role, in one transaction: each organization sees only its own rows, and nothing is seen without an
    organization. The problems found, and how many rows the organizations saw in all (none would prove nothing)."""
    problems: list[str] = []
    seen = 0
    # the tables the app may read (the outbox, for one, it only writes)
    tables = [
        t for t in tables if _rows(app, "SELECT has_table_privilege(%s, 'SELECT')", [f"public.{_quote(t)}"])[0][0]
    ]
    for organization in [*organizations, ""]:
        _rows(app, "SELECT set_config('app.org_id', %s, true)", [organization])
        for table in tables:
            count, foreign = _rows(
                app,
                f"SELECT count(*), count(*) FILTER (WHERE organization_id::text <> %s) FROM public.{_quote(table)}",  # noqa: S608  # nosemgrep  # a table name from the catalogue, quoted
                [organization],
            )[0]
            if not organization and count:
                problems.append(f"{table}: {count} rows seen without an organization")
            elif foreign:
                problems.append(f"{table}: {foreign} rows of other organizations seen by {organization}")
            elif organization:
                seen += int(count)
    _rows(app, "SELECT set_config('app.org_id', '', true)")
    return problems, seen


def stored_keys(cursor: Any) -> list[str]:
    """The objects the database needs: files available to people and exports ready to download."""
    return [
        key
        for (key,) in _rows(
            cursor,
            "SELECT storage_key FROM files_file WHERE status = 'available' UNION "
            "SELECT storage_key FROM lifecycle_export WHERE status = 'ready' AND storage_key <> '' ORDER BY 1",
        )
    ]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def back_up_files(s3: Any, bucket: str, keys: Iterable[str], folder: Path) -> dict[str, dict[str, Any]]:
    """Copy each object to `folder` and write a manifest of sizes and checksums; a missing object is listed as such."""
    manifest: dict[str, dict[str, Any]] = {}
    for key in keys:
        target = folder / "objects" / key
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            s3.download_file(bucket, key, str(target))
        except ClientError:
            manifest[key] = {"missing": True}
            continue
        manifest[key] = {"size": target.stat().st_size, "sha256": _sha256(target)}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return manifest


def check_files(folder: Path, keys: Iterable[str], recorded: dict[str, str]) -> list[str]:
    """The backup holds every key the restored database needs, each as its manifest (and the database) says."""
    manifest = json.loads((folder / "manifest.json").read_text())
    problems: list[str] = []
    for key in keys:
        entry = manifest.get(key)
        path = folder / "objects" / key
        if not entry or entry.get("missing"):
            problems.append(f"{key}: not in the backup")
        elif not path.is_file() or _sha256(path) != entry["sha256"]:
            problems.append(f"{key}: the copy does not match its manifest")
        elif recorded.get(key) and recorded[key] != entry["sha256"]:
            problems.append(f"{key}: the copy does not match the checksum the database recorded")
    return problems


def put_back_files(s3: Any, bucket: str, folder: Path) -> list[str]:
    """Upload each backed-up object that the store is missing or holds at another size; the keys uploaded."""
    manifest = json.loads((folder / "manifest.json").read_text())
    uploaded = []
    for key, entry in sorted(manifest.items()):
        if entry.get("missing"):
            continue
        try:
            size = s3.head_object(Bucket=bucket, Key=key)["ContentLength"]
        except ClientError:
            size = None
        if size != entry["size"]:
            s3.upload_file(str(folder / "objects" / key), bucket, key)
            uploaded.append(key)
    return uploaded
