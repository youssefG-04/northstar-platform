"""Content inspection before malware scanning (ADR-0009; THREAT_MODEL TM-15; ST-FILE-01/02).

Decides from the bytes, never from the name or the declared type alone:
- the extension must be on the allowlist and the declared type must be the one the allowlist expects;
- the content's magic bytes must match that type (a .pdf that is really a PNG, or an executable, is rejected);
- binary formats must not carry HTML/script markers near the start (polyglot files such as PDF/HTML);
- ZIP-based formats are checked for decompression bombs (entries, total size, compression ratio);
- SVG, HTML and executables are not on the allowlist.
"""

import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass

import puremagic


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""
    detected_type: str = ""


@dataclass(frozen=True)
class Limits:
    max_bytes: int
    zip_max_uncompressed: int
    zip_max_ratio: int
    zip_max_entries: int


def _starts(*prefixes: bytes) -> Callable[[bytes], bool]:
    return lambda data: any(data.startswith(p) for p in prefixes)


def _webp(data: bytes) -> bool:
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def _ooxml(folder: str) -> Callable[[bytes], bool]:
    def check(data: bytes) -> bool:
        if not data.startswith(b"PK\x03\x04"):
            return False
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            return False
        return "[Content_Types].xml" in names and any(n.startswith(folder) for n in names)

    return check


def _text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return True


@dataclass(frozen=True)
class FileType:
    mime: str
    matches: Callable[[bytes], bool]
    binary: bool = True
    zip_based: bool = False


ALLOWED: dict[str, FileType] = {
    "pdf": FileType("application/pdf", _starts(b"%PDF-")),
    "png": FileType("image/png", _starts(b"\x89PNG\r\n\x1a\n")),
    "jpg": FileType("image/jpeg", _starts(b"\xff\xd8\xff")),
    "jpeg": FileType("image/jpeg", _starts(b"\xff\xd8\xff")),
    "gif": FileType("image/gif", _starts(b"GIF87a", b"GIF89a")),
    "webp": FileType("image/webp", _webp),
    "txt": FileType("text/plain", _text, binary=False),
    "csv": FileType("text/csv", _text, binary=False),
    "docx": FileType(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", _ooxml("word/"), zip_based=True
    ),
    "xlsx": FileType(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _ooxml("xl/"), zip_based=True
    ),
    "pptx": FileType(
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", _ooxml("ppt/"), zip_based=True
    ),
    "zip": FileType("application/zip", _starts(b"PK\x03\x04", b"PK\x05\x06"), zip_based=True),
}
# Served inline-safe types keep their type on download; everything else is application/octet-stream.
TRUSTED_RENDER_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"})
HTML_MARKERS = (b"<html", b"<script", b"<!doctype html", b"<svg", b"<iframe", b"javascript:")


def extension_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def check_declared(name: str, declared_type: str) -> str | None:
    """At intent time: the error code, or None when the extension and declared type are allowed together."""
    file_type = ALLOWED.get(extension_of(name))
    if file_type is None:
        return "files.type_not_allowed"
    if declared_type.split(";")[0].strip().lower() != file_type.mime:
        return "files.type_not_allowed"
    return None


def _detected(data: bytes) -> str:
    try:
        return str(puremagic.from_string(data, mime=True) or "")
    except puremagic.PureError:
        return ""


def _zip_bomb(data: bytes, limits: Limits) -> str | None:
    try:
        entries = zipfile.ZipFile(io.BytesIO(data)).infolist()
    except zipfile.BadZipFile:
        return "files.corrupt_archive"
    if len(entries) > limits.zip_max_entries:
        return "files.archive_too_many_entries"
    total = sum(e.file_size for e in entries)
    if total > limits.zip_max_uncompressed:
        return "files.archive_too_large"
    for entry in entries:
        if entry.file_size > 1_000_000 and entry.file_size > limits.zip_max_ratio * max(entry.compress_size, 1):
            return "files.archive_ratio"
    return None


def inspect(data: bytes, name: str, declared_type: str, limits: Limits) -> Verdict:
    if len(data) > limits.max_bytes:
        return Verdict(False, "files.too_large")
    if not data:
        return Verdict(False, "files.empty")
    file_type = ALLOWED.get(extension_of(name))
    if file_type is None or check_declared(name, declared_type):
        return Verdict(False, "files.type_not_allowed", _detected(data))
    if not file_type.matches(data):
        return Verdict(False, "files.type_mismatch", _detected(data))
    if file_type.binary and any(marker in data[:4096].lower() for marker in HTML_MARKERS):
        return Verdict(False, "files.polyglot", file_type.mime)
    if file_type.zip_based:
        problem = _zip_bomb(data, limits)
        if problem:
            return Verdict(False, problem, file_type.mime)
    return Verdict(True, "", file_type.mime)
