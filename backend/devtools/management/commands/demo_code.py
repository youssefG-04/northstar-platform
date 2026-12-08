"""The current two-factor code of a demo or e2e account, so signing in locally needs no authenticator app.

Reads the seed file `e2e_reset` wrote. Development only: the secrets in it are fixed and published in this repository.
"""

import base64
import hashlib
import hmac
import json
import struct
import time
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError


def totp(secret: str, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    """RFC 6238 with SHA-1, as authenticator apps compute it."""
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    counter = struct.pack(">Q", int((time.time() if at is None else at) // step))
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**digits).zfill(digits)


class Command(BaseCommand):
    help = "Print the current two-factor code of a demo account (development only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--seed", required=True, help="the seed file written by e2e_reset")
        parser.add_argument("--who", default="owner", help="owner, admin, hr, finance or lotus")

    def handle(self, *args: Any, **options: Any) -> None:
        path = Path(options["seed"])
        if not path.exists():
            raise CommandError(f"{path} not found: run `make demo` first")
        account = json.loads(path.read_text()).get(options["who"])
        if not account or "totp_secret" not in account:
            raise CommandError(f"no two-factor account called {options['who']!r} in {path}")
        self.stdout.write(f"{account['email']}  code {totp(account['totp_secret'])}  (changes every 30 s)")
