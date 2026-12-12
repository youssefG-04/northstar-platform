"""ST-IMP-01: the legacy toolkit opens the legacy SQLite database read-only and fails safely on a malformed file
(docs/migration/tools/common.py). The importer itself never reads SQLite: it reads only a validated, checksummed
interchange (test_legacy_import.py, N-24)."""

import hashlib
import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path
from types import ModuleType

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "docs" / "migration" / "tools"


def _common() -> ModuleType:
    spec = importlib.util.spec_from_file_location("legacy_common", TOOLS / "common.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ST_IMP_01_the_legacy_database_is_opened_read_only(tmp_path: Path) -> None:
    source = tmp_path / "copy.sqlite3"
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("CREATE TABLE employees (id INTEGER PRIMARY KEY, name TEXT)")
        db.execute("INSERT INTO employees (name) VALUES ('Hana')")
    before = _digest(source)
    with closing(_common().open_ro(source)) as legacy:
        _refuses_writes(legacy)
    assert _digest(source) == before


def _refuses_writes(legacy: sqlite3.Connection) -> None:
    assert [dict(r) for r in legacy.execute("SELECT name FROM employees")] == [{"name": "Hana"}]
    for statement in (
        "INSERT INTO employees (name) VALUES ('Omar')",
        "DELETE FROM employees",
        "DROP TABLE employees",
        "CREATE TABLE planted (x)",
    ):
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            legacy.execute(statement)


@pytest.mark.parametrize("content", [b"not a database at all" * 100, b"SQLite format 3\x00" + b"\xff" * 4000])
def test_ST_IMP_01_a_malformed_file_fails_safely_and_is_left_as_it_was(tmp_path: Path, content: bytes) -> None:
    source = tmp_path / "copy.sqlite3"
    source.write_bytes(content)
    common = _common()
    with closing(common.open_ro(source)) as legacy, pytest.raises(sqlite3.DatabaseError):
        common.tables(legacy)
    assert source.read_bytes() == content


def test_ST_IMP_01_an_empty_file_reads_as_nothing_and_stays_empty(tmp_path: Path) -> None:
    source = tmp_path / "copy.sqlite3"
    source.touch()
    common = _common()
    with closing(common.open_ro(source)) as legacy:
        assert common.tables(legacy) == []
    assert source.read_bytes() == b""


def test_ST_IMP_01_a_missing_file_is_never_created(tmp_path: Path) -> None:
    with pytest.raises(sqlite3.OperationalError):
        _common().open_ro(tmp_path / "missing.sqlite3")
    assert not (tmp_path / "missing.sqlite3").exists()
