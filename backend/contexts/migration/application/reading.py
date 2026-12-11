"""Reading an interchange directory (MIGRATION_STRATEGY §3): every file checked against the manifest as it is read,
and the small conversions every part of the import shares."""

import json
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from ..domain import interchange as ic
from ..domain.interchange import InterchangeError


class Interchange:
    """An interchange directory whose files are checked against the manifest as they are read."""

    def __init__(self, root: Path) -> None:
        self.root = root
        try:
            raw = (root / "manifest.json").read_bytes()
            self.manifest_sha256 = ic.sha256(raw)
            self.manifest = ic.manifest(json.loads(raw))
            self.report: dict[str, Any] = json.loads((root / "reconciliation.json").read_bytes())
        except (OSError, json.JSONDecodeError) as error:
            raise InterchangeError(f"cannot read the interchange: {error}") from None
        ic.validated(self.report)
        for name, digest in self.manifest.files.items():
            if ic.sha256(self._bytes(name)) != digest:
                raise InterchangeError(f"{name} does not match the manifest (changed after validation)")
        self.organization_id = uuid.UUID(self.manifest.organization_id)

    def _bytes(self, name: str) -> bytes:
        path = (self.root / name).resolve()
        if self.root.resolve() not in path.parents:
            raise InterchangeError(f"{name}: outside the interchange directory")
        try:
            return path.read_bytes()
        except OSError as error:
            raise InterchangeError(f"{name}: {error}") from None

    def rows(self, name: str) -> list[dict[str, Any]]:
        """Only files listed in the manifest are read, so every row read was hashed."""
        if name not in self.manifest.files:
            return []
        return ic.lines(self._bytes(name))

    def entity(self, entity: str) -> list[dict[str, Any]]:
        return self.rows(f"entities/{entity}.ndjson")

    def entities(self) -> list[str]:
        return sorted(n.removeprefix("entities/").removesuffix(".ndjson") for n in self.manifest.files
                      if n.startswith("entities/"))  # fmt: skip

    def archives(self) -> list[str]:
        return sorted(n.removeprefix("archive/").removesuffix(".ndjson") for n in self.manifest.files
                      if n.startswith("archive/"))  # fmt: skip


def uuid_or_none(value: Any) -> uuid.UUID | None:
    return uuid.UUID(str(value)) if value else None


def date_or_none(value: Any) -> date | None:
    return date.fromisoformat(str(value)) if value else None


def note(review: list[dict[str, Any]], entity: str, kind: str, detail: str, record_id: Any = None) -> None:
    review.append({"entity": entity, "id": str(record_id) if record_id else None, "kind": kind, "detail": detail,
                   "source": "importer"})  # fmt: skip
