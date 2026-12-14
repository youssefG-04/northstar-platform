"""The pilot rehearsal (S1.13 part 5): `make pilot-rehearsal`.

MIGRATION_STRATEGY §7 on this Mac, from the legacy database to people signed in, timed step by step:

1. the legacy database (and its write-ahead log) is hashed and copied byte for byte: SQLite never opens the
   original, and its hash is checked again at the end;
2. the migration toolkit profiles the copy, transforms it into the interchange and validates it (25 checks);
3. a fresh database (`NS_DB_NAME`, ending in `_pilot`) is created and migrated, and the interchange imported into a
   new organization (`import_legacy`), with its post-load reconciliation;
4. one person of each role signs in for the first time (devtools.pilot) and opens their pages.

The report, without personal details, goes to `--out` as JSON (`report.json`) and Markdown (`import.md`). Everything
else in that folder (the copy, the profile, the interchange: personal data) is removed afterwards, and the database
dropped, unless `--keep`.
"""

import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connections
from psycopg import sql

from contexts.migration.application import importer
from contexts.migration.domain.interchange import InterchangeError
from contexts.migration.management.commands.import_legacy import markdown
from devtools import pilot
from devtools.management.commands.e2e_reset import recreate_database

TOOLKIT = Path(settings.BASE_DIR).parent / "docs" / "migration" / "tools"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def toolkit(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  # the repository's own stdlib scripts
        [sys.executable, str(TOOLKIT / script), *args], capture_output=True, text=True, check=False
    )


class Command(BaseCommand):
    help = "Rehearse a pilot agency's move from the legacy platform, from its database to people signed in."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--legacy-db", type=Path, required=True, help="the legacy SQLite database (read only)")
        parser.add_argument("--legacy-data", type=Path, required=True, help="the legacy data folder (uploads)")
        parser.add_argument("--slug", required=True, help="the agency's tenant slug (makes ids deterministic)")
        parser.add_argument("--date", default=date.today().isoformat(), help="the migration date")
        parser.add_argument("--seats", type=int, default=None)
        parser.add_argument("--country", default="")
        parser.add_argument("--out", type=Path, required=True)
        parser.add_argument("--keep", action="store_true", help="keep the database, the copy and the interchange")

    def handle(self, *args: Any, **options: Any) -> None:
        name = str(settings.DATABASES["default"]["NAME"])
        if not name.endswith("_pilot"):
            raise CommandError(f"refusing to use {name!r}: set NS_DB_NAME to a database ending in _pilot")
        original: Path = options["legacy_db"].resolve()
        if not original.is_file():
            raise CommandError(f"no legacy database at {original}")
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        work = options["out"] / f"pilot-{stamp}"
        work.mkdir(parents=True)
        copy, interchange = work / "copy.sqlite3", work / "interchange"
        report: dict[str, Any] = {"database": name, "slug": options["slug"], "migration date": options["date"]}
        seconds: dict[str, float] = {}
        problems: list[str] = []

        def timed(step: str, started: float) -> None:
            seconds[step] = round(time.monotonic() - started, 1)
            self.stdout.write(f"{step}: {seconds[step]} s")

        try:
            started = time.monotonic()
            # the original's files are only read, byte for byte; SQLite opens the copies, never the original
            originals = [p for p in (original, Path(f"{original}-wal")) if p.is_file()]
            before = {p.name: sha256(p) for p in originals}
            raw = work / "raw"
            raw.mkdir()
            for p in originals:
                shutil.copyfile(p, raw / p.name.replace(original.name, "legacy.sqlite3"))
            source = sqlite3.connect(raw / "legacy.sqlite3")
            target = sqlite3.connect(copy)
            with target:
                source.backup(target)
            source.close()
            target.close()
            shutil.rmtree(raw)
            timed("freeze copy (hash and copy)", started)

            steps: list[tuple[str, str, list[str]]] = [
                ("profile", "profile_legacy.py", [str(work / "profile.json")]),
                ("transform", "transform.py", [str(interchange), options["slug"], options["date"]]),
                ("validate (25 checks)", "validate.py", [str(interchange)]),
            ]
            for step, script, out in steps:
                started = time.monotonic()
                done = toolkit(script, str(copy), str(options["legacy_data"]), *out)
                timed(step, started)
                if done.returncode != 0:
                    tail = (done.stdout + done.stderr).strip().splitlines()[-5:]
                    raise CommandError(f"{step} failed: " + " | ".join(tail))
            validation = json.loads((interchange / "reconciliation.json").read_text())
            report["toolkit checks"] = _check_counts(validation)

            started = time.monotonic()
            recreate_database(name, bucket=True)
            timed("fresh database (create and migrate)", started)

            started = time.monotonic()
            outcome = importer.run(
                interchange, signed_off_by=f"pilot rehearsal {options['date']} (review queue not signed off)",
                seats=options["seats"], country=options["country"], dry_run=False,
            )  # fmt: skip
            timed("import and reconciliation", started)
            (work / "import.md").write_text(markdown(outcome))
            report["reconciliation"] = {
                "passed": sum(r["status"] == "PASS" for r in outcome.reconciliation),
                "failed": [r["item"] for r in outcome.reconciliation if r["status"] != "PASS"],
            }
            report["loaded"] = outcome.counts
            report["kept aside"] = sum(outcome.held.values())
            report["review items"] = len(outcome.review)

            started = time.monotonic()
            people, found = pilot.check(outcome.organization_id, outcome.counts)
            timed("first sign-in of each role", started)
            report["first sign-ins"] = people
            problems += found

            after = {p.name: sha256(p) for p in originals}
            report["legacy original unchanged"] = after == before
            if after != before:
                problems.append("the legacy database changed during the rehearsal")
        except importer.ReconciliationFailed as failed:
            problems.append(str(failed))
        except InterchangeError as refused:
            problems.append(f"the import refused the interchange: {refused}")
        finally:
            report["seconds"] = seconds
            report["from freeze to signed in"] = round(sum(seconds.values()), 1)
            report["problems"] = problems
            report["passed"] = not problems and "first sign-ins" in report
            (work / "report.json").write_text(json.dumps(report, indent=1, default=str))
            if not options["keep"]:  # everything with personal details: only the report and import.md stay
                for path in work.iterdir():
                    if path.name not in ("report.json", "import.md"):
                        shutil.rmtree(path) if path.is_dir() else path.unlink()
                try:
                    drop_database(name)
                except psycopg.Error as error:  # never hide what went wrong before
                    self.stderr.write(f"could not drop {name}: {error}")
        self.stdout.write(f"report in {work}")
        if problems or not report["passed"]:
            raise CommandError("the rehearsal found problems: " + "; ".join(problems))
        if options["keep"]:
            self.stdout.write(f"{name} is kept for a look: `NS_DB_NAME={name} NS_CACHE_URL=<its Valkey db> make dev`")
        self.stdout.write(self.style.SUCCESS(f"rehearsal passed in {report['from freeze to signed in']} s"))


def drop_database(name: str) -> None:
    owner = settings.DATABASES["owner"]
    for alias in connections:
        connection = connections[alias]
        if hasattr(connection, "close_pool"):
            connection.close_pool()  # the app role's pooled connections, which the owner may not end
    connections.close_all()
    with psycopg.connect(
        host=str(owner["HOST"]), port=str(owner["PORT"]), dbname="postgres",
        user=str(owner["USER"]), password=str(owner["PASSWORD"]), autocommit=True,
    ) as conn:  # fmt: skip
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _check_counts(validation: Any) -> dict[str, int]:
    checks = validation.get("checks", validation) if isinstance(validation, dict) else validation
    statuses = [c.get("status") for c in checks] if isinstance(checks, list) else []
    return {"passed": statuses.count("PASS"), "failed": statuses.count("FAIL"), "warned": statuses.count("WARN")}
