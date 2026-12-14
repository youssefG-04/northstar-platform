"""G-REL-5: the restore drill finds what a restore lost (devtools.drill; ADR-0056). The drill itself runs with
`make restore-drill` against a local database; here its checks run against the test database."""

import hashlib
from pathlib import Path
from typing import Any

import pytest
from psycopg import sql

from contexts.files import storage
from devtools import drill
from tests.support import World, raw_connect


def test_G_REL_5_the_drill_finds_what_a_restore_lost(worlds: tuple[World, World]) -> None:
    # psycopg commits a connection's work when its `with` block ends: the damage below must be rolled back instead
    with raw_connect("owner") as conn, conn.transaction(force_rollback=True), conn.cursor() as cur:
        original = drill.facts(cur)
        assert drill.compare(original, drill.facts(cur)) == []
        assert original["rows"]["tenancy_organization"][0] >= 2

        cur.execute("UPDATE tenancy_organization SET name = name || '.' WHERE id = %s", [worlds[0].organization_id])
        cur.execute("ALTER TABLE crm_company NO FORCE ROW LEVEL SECURITY")
        cur.execute("SELECT policyname FROM pg_policies WHERE tablename = 'crm_company' LIMIT 1")
        policy = cur.fetchone()
        assert policy
        cur.execute(sql.SQL("DROP POLICY {} ON crm_company").format(sql.Identifier(str(policy[0]))))
        cur.execute("REVOKE SELECT ON crm_company FROM ns_app")
        cur.execute("ALTER TABLE crm_company DROP CONSTRAINT crm_company_pkey CASCADE")
        found = " ".join(drill.compare(original, drill.facts(cur)))
        for lost in ("rows: tenancy_organization", "row level security", "policies", "grants", "constraints"):
            assert lost in found, lost


def test_G_REL_5_definitions_printed_again_after_a_restore_are_the_same() -> None:
    before = "CHECK (((status)::text = ANY ((ARRAY['draft'::character varying, 'void'::character varying])::text[])))"
    after = (
        "CHECK (((status)::text = ANY (ARRAY[('draft'::character varying)::text, ('void'::character varying)::text])))"
    )
    assert drill._plain(before) == drill._plain(after)
    assert drill._plain(before) != drill._plain(before.replace("'void'", "'issued'"))


def test_G_REL_5_the_app_role_sees_one_organization_at_a_time(worlds: tuple[World, World]) -> None:
    organizations = [str(w.organization_id) for w in worlds]
    with raw_connect("owner") as owner, raw_connect("app") as app:
        tables = drill.tenant_tables(owner.cursor())
        assert "crm_company" in tables
        problems, seen = drill.isolation(app.cursor(), tables, organizations)
        assert (problems, seen > 0) == ([], True)
        # the owner bypasses row-level security: the probe sees both organizations' rows, and says so
        problems, _ = drill.isolation(owner.cursor(), tables, organizations)
        assert any("rows of other organizations" in p for p in problems)
        assert any("without an organization" in p for p in problems)


@pytest.fixture
def stored(tmp_path: Path) -> Any:
    s3, bucket = storage.client(), storage.bucket()
    keys = [f"org/drill/test/{n}" for n in ("a.txt", "b.txt")]
    for n, key in enumerate(keys):
        s3.put_object(Bucket=bucket, Key=key, Body=f"file {n}".encode())
    yield s3, bucket, keys
    for key in keys:
        s3.delete_object(Bucket=bucket, Key=key)


def test_G_REL_5_files_are_copied_checked_and_put_back(stored: Any, tmp_path: Path) -> None:
    s3, bucket, keys = stored
    manifest = drill.back_up_files(s3, bucket, [*keys, "org/drill/test/gone.txt"], tmp_path)
    assert manifest["org/drill/test/gone.txt"] == {"missing": True}
    recorded = {keys[0]: hashlib.sha256(b"file 0").hexdigest()}
    assert drill.check_files(tmp_path, keys, recorded) == []
    assert drill.check_files(tmp_path, ["org/drill/test/gone.txt"], {}) == [
        "org/drill/test/gone.txt: not in the backup"
    ]
    assert drill.check_files(tmp_path, keys[:1], {keys[0]: "0" * 64}) == [
        f"{keys[0]}: the copy does not match the checksum the database recorded"
    ]

    s3.delete_object(Bucket=bucket, Key=keys[1])  # lost from the store
    assert drill.put_back_files(s3, bucket, tmp_path) == [keys[1]]
    assert s3.get_object(Bucket=bucket, Key=keys[1])["Body"].read() == b"file 1"
    assert drill.put_back_files(s3, bucket, tmp_path) == []  # nothing missing: nothing uploaded

    (tmp_path / "objects" / keys[0]).write_bytes(b"changed")
    assert drill.check_files(tmp_path, keys[:1], {}) == [f"{keys[0]}: the copy does not match its manifest"]


def test_G_REL_5_the_drill_check_leaves_the_database_as_it_was(worlds: tuple[World, World]) -> None:
    with raw_connect("owner") as conn, conn.cursor() as cur:
        before = drill.facts(cur)
    test_G_REL_5_the_drill_finds_what_a_restore_lost(worlds)
    with raw_connect("owner") as conn, conn.cursor() as cur:
        assert drill.compare(before, drill.facts(cur)) == []
