"""What an organization's export holds and how long it is kept (S1.12 part 2; FR-TEN-05, N-20). Pure Python."""

import re
from datetime import date, datetime, timedelta

FORMAT = 1  # manifest.json "format": raised when the archive's layout changes
KEEP_DAYS = 7  # the archive is deleted after a week; a new one can be asked for at any time
STATUSES = ("queued", "running", "ready", "failed", "expired")
OPEN = ("queued", "running")

# Platform machinery, not the organization's records: messages waiting to be published, replay protection for
# requests, which events each handler has seen, and the exports themselves.
SKIPPED_TABLES = frozenset({"kernel_outboxevent", "kernel_idempotencykey", "kernel_processedevent", "lifecycle_export"})
# Secrets and their stand-ins never leave: hashes of links and invitation tokens, encrypted identity numbers and
# the index that finds them. The clear identity numbers are not exported either (decision 3 of part 2).
SECRET_SUFFIXES = ("_hash", "_encrypted")
SECRET_COLUMNS = frozenset({"national_id_index"})


def left_out(column: str) -> bool:
    return column in SECRET_COLUMNS or column.endswith(SECRET_SUFFIXES)


def expires_at(finished: datetime) -> datetime:
    return finished + timedelta(days=KEEP_DAYS)


def archive_name(organization: str, day: date) -> str:
    """northstar-export-nile-creative-2026-12-10.zip; a name without Latin letters becomes "organization"."""
    slug = re.sub(r"[^a-z0-9]+", "-", organization.lower()).strip("-")[:60].strip("-") or "organization"
    return f"northstar-export-{slug}-{day.isoformat()}.zip"
