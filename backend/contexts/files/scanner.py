"""ClamAV (clamd) INSTREAM client (ADR-0009). clamd runs as its own service, so its GPL licence does not extend to
our code. Any failure to get a verdict raises ScannerUnavailable: the file stays in `scanning` and the task retries
(a file is never made available without a clean scan)."""

import socket
import struct
from dataclasses import dataclass

from django.conf import settings

CHUNK = 64 * 1024


class ScannerUnavailable(OSError):
    pass


@dataclass(frozen=True)
class ScanResult:
    clean: bool
    signature: str = ""


def scan(data: bytes) -> ScanResult:
    try:
        with socket.create_connection((settings.NS_CLAMAV_HOST, settings.NS_CLAMAV_PORT), timeout=60) as sock:
            sock.sendall(b"zINSTREAM\0")
            for start in range(0, len(data), CHUNK):
                chunk = data[start : start + CHUNK]
                sock.sendall(struct.pack(">I", len(chunk)) + chunk)
            sock.sendall(struct.pack(">I", 0))
            reply = b""
            while not reply.endswith(b"\0"):
                part = sock.recv(4096)
                if not part:
                    break
                reply += part
    except OSError as exc:
        raise ScannerUnavailable(str(exc)) from exc
    text = reply.decode(errors="replace").strip("\0\n ")
    if text.endswith(" OK"):
        return ScanResult(clean=True)
    if text.endswith(" FOUND"):
        return ScanResult(clean=False, signature=text.removeprefix("stream: ").removesuffix(" FOUND"))
    raise ScannerUnavailable(f"unexpected clamd reply: {text[:120]}")
