"""The restore drill on this Mac (G-REL-5; ADR-0056): `make restore-drill DB=northstar_perf`.

1. Backs the database up as `make db-backup` does, and copies the files it refers to with their checksums.
2. Restores the backup into a new database beside it, `<name>_restore`: the original is never written to.
3. Reconciles the copy with the original (devtools.drill): rows, schema, row-level security, grants; checks that the
   app role sees one organization's rows only; checks the files' copies and puts back any the store is missing.
4. Records how long each step took in .local/drills; the restore and its checks are the recovery time.

The restored database, the backup and the files' copies are removed afterwards unless --keep is given.
"""

import json
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from psycopg import sql

from contexts.files import storage
from devtools import drill


def _connect(database: str, *, app: bool = False, autocommit: bool = False) -> psycopg.Connection[Any]:
    """Straight to PostgreSQL, as the owner (or the app role): PgBouncer signs in as the app role only."""
    owner = settings.DATABASES["owner"]
    who = settings.DATABASES["default"] if app else owner
    return psycopg.connect(
        host=str(owner["HOST"]),
        port=str(owner["PORT"]),
        dbname=database,
        user=str(who["USER"]),
        password=str(who["PASSWORD"]),
        autocommit=autocommit,
    )


def _timed(timings: dict[str, float], step: str, started: float) -> None:
    timings[step] = round(time.monotonic() - started, 1)


class Command(BaseCommand):
    help = "Back a local database up, restore it beside the original, reconcile the two and time it (G-REL-5)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--database", default="northstar_perf")
        parser.add_argument("--out", required=True, help="where the report goes (and the backup while it runs)")
        parser.add_argument("--keep", action="store_true", help="keep the restored database and the backup")

    def _drill(self, source: str, target: str, backup: Path, files: Path, stamp: str) -> dict[str, Any]:
        timings: dict[str, float] = {}
        s3, bucket = storage.client(), storage.bucket()

        started = time.monotonic()
        drill.dump(source, backup)
        _timed(timings, "database backup", started)
        started = time.monotonic()
        with _connect(source) as conn:
            manifest = drill.back_up_files(s3, bucket, drill.stored_keys(conn.cursor()), files)
        _timed(timings, "files backup", started)
        self.stdout.write(
            f"backed up {source} ({backup.stat().st_size / 1e6:.1f} MB) and {len(manifest)} files "
            f"({sum(e.get('size', 0) for e in manifest.values()) / 1e6:.1f} MB)"
        )

        recovery = time.monotonic()
        started = recovery
        with _connect("postgres", autocommit=True) as server:
            server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(target)))
            server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
        restored = drill.restore(backup, target)
        _timed(timings, "database restore", started)

        started = time.monotonic()
        with _connect(source) as original, _connect(target) as copy:
            restored_facts = drill.facts(copy.cursor())
            differences = drill.compare(drill.facts(original.cursor()), restored_facts)
            tables = drill.tenant_tables(copy.cursor())
            organizations = [
                str(o)
                for (o,) in copy.execute(
                    "SELECT organization_id FROM iam_membership GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 2"
                ).fetchall()
            ]
            keys = drill.stored_keys(copy.cursor())
            recorded = dict(copy.execute("SELECT storage_key, sha256 FROM files_file WHERE sha256 <> ''").fetchall())
            rows = sum(count for count, _ in restored_facts["rows"].values())
        _timed(timings, "reconciliation", started)
        started = time.monotonic()
        with _connect(target, app=True) as app:
            leaks, seen = drill.isolation(app.cursor(), tables, organizations)
        _timed(timings, "isolation", started)
        started = time.monotonic()
        file_problems = drill.check_files(files, keys, recorded)
        put_back = drill.put_back_files(s3, bucket, files)
        _timed(timings, "files check and put back", started)
        timings["recovery (restore and checks)"] = round(time.monotonic() - recovery, 1)

        problems = [*(f"pg_restore: {line}" for line in restored.stderr.splitlines() if line.strip())]
        problems += differences + leaks + file_problems
        if restored.returncode:
            problems.append(f"pg_restore ended with {restored.returncode}")
        if not seen:
            problems.append("the organizations probed saw no rows: the isolation check proved nothing")
        report = {
            "database": source,
            "restored as": target,
            "backup taken at": stamp,
            "backup bytes": backup.stat().st_size,
            "tables": len(restored_facts["rows"]),
            "tables probed for isolation": len(tables),
            "rows": rows,
            "files": len(keys),
            "files put back": put_back,
            "organizations probed": organizations,
            "rows the probed organizations saw": seen,
            "seconds": timings,
            "problems": problems,
            "passed": not problems,
        }
        return report

    def handle(self, *args: Any, **options: Any) -> None:
        source: str = options["database"]
        target = f"{source}_restore"
        if source.endswith("_restore"):
            raise CommandError("the database to drill is the original, not a restored copy")
        with _connect("postgres", autocommit=True) as server:
            if not server.execute("SELECT 1 FROM pg_database WHERE datname = %s", [source]).fetchone():
                raise CommandError(f"no database {source!r}")
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        out = Path(options["out"])
        backup = out / f"{source}-{stamp}.dump"
        files = out / f"{source}-{stamp}-files"
        files.mkdir(parents=True)
        try:
            report = self._drill(source, target, backup, files, stamp)
            (out / f"restore-drill-{stamp}.json").write_text(json.dumps(report, indent=1))
        finally:
            if not options["keep"]:
                with _connect("postgres", autocommit=True) as server:
                    server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(target)))
                backup.unlink(missing_ok=True)
                shutil.rmtree(files, ignore_errors=True)

        timings, problems = report["seconds"], report["problems"]
        for step, seconds in timings.items():
            self.stdout.write(f"{step:32} {seconds:8.1f} s")
        self.stdout.write(
            f"{report['rows']:,} rows; {report['tables probed for isolation']} tables under row-level security probed; "
            f"{report['files']} files"
        )
        if problems:
            for problem in problems[:40]:
                self.stderr.write(problem)
            raise CommandError(f"restore drill FAILED: {len(problems)} problems (report in {out})")
        self.stdout.write(self.style.SUCCESS(f"restore drill passed (report in {out})"))
