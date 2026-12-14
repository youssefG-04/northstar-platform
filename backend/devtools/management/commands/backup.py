"""Back up a local database and the files it needs, or put the files back (RUNBOOKS; ADR-0056).

    make backup [DB=northstar]                         .local/backups/<db>-<time>/: database.dump, files/
    make files-restore FROM=.local/backups/<db>-<time>  uploads the backed-up files the store is missing

The database is put back with `make db-restore` (over a database) or restored beside it first (RUNBOOKS §3).
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from contexts.files import storage
from devtools import drill


def _owner(database: str) -> psycopg.Connection[Any]:
    owner = settings.DATABASES["owner"]
    return psycopg.connect(
        host=str(owner["HOST"]),
        port=str(owner["PORT"]),
        dbname=database,
        user=str(owner["USER"]),
        password=str(owner["PASSWORD"]),
    )


class Command(BaseCommand):
    help = "Back up a local database and its files, or put a backup's files back."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--database", default="northstar")
        parser.add_argument("--out", help="where the backup's folder is made")
        parser.add_argument("--put-back-files", metavar="FOLDER", help="a backup's folder: upload its missing files")

    def handle(self, *args: Any, **options: Any) -> None:
        s3, bucket = storage.client(), storage.bucket()
        if options["put_back_files"]:
            folder = Path(options["put_back_files"]) / "files"
            if not (folder / "manifest.json").is_file():
                raise CommandError(f"no files backup in {folder}")
            uploaded = drill.put_back_files(s3, bucket, folder)
            self.stdout.write(f"put back {len(uploaded)} files" + "".join(f"\n  {key}" for key in uploaded))
            return
        if not options["out"]:
            raise CommandError("--out is required to take a backup")
        database = options["database"]
        with _owner("postgres") as server:
            if not server.execute("SELECT 1 FROM pg_database WHERE datname = %s", [database]).fetchone():
                raise CommandError(f"no database {database!r}")
        folder = Path(options["out"]) / f"{database}-{datetime.now(UTC):%Y%m%d-%H%M%S}"
        (folder / "files").mkdir(parents=True)
        drill.dump(database, folder / "database.dump")
        with _owner(database) as conn:
            manifest = drill.back_up_files(s3, bucket, drill.stored_keys(conn.cursor()), folder / "files")
        missing = [key for key, entry in manifest.items() if entry.get("missing")]
        self.stdout.write(
            f"backed up {database} and {len(manifest) - len(missing)} files to {folder}"
            + (f"; {len(missing)} files were already missing from the store" if missing else "")
        )
