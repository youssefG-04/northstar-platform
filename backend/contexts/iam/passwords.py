"""Breached-password check (ST-AUTHN-04; SECURITY_ARCHITECTURE §4): Have I Been Pwned range API (k-anonymity).

Only the first 5 hex characters of the SHA-1 leave the server. If the service is unreachable the check fails OPEN
(logged), so an outage cannot block every sign-up; length, similarity and common-password validators still apply.
"""

import hashlib
import logging
import urllib.request
from collections.abc import Callable
from typing import Any

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)
RangeFetcher = Callable[[str], str]
RANGE_URL = "https://api.pwnedpasswords.com/range/"


def fetch_range(prefix: str) -> str:
    request = urllib.request.Request(  # noqa: S310 - fixed https URL
        RANGE_URL + prefix, headers={"Add-Padding": "true", "User-Agent": "northstar-password-check"}
    )
    with urllib.request.urlopen(request, timeout=3) as response:  # noqa: S310
        return str(response.read().decode())


class BreachedPasswordValidator:
    def __init__(self, fetcher: RangeFetcher | str | None = None, min_count: int = 1) -> None:
        if isinstance(fetcher, str):
            from django.utils.module_loading import import_string

            fetcher = import_string(fetcher)
        self.fetcher: RangeFetcher = fetcher or fetch_range  # type: ignore[assignment]
        self.min_count = min_count

    def times_breached(self, password: str) -> int | None:
        digest = hashlib.sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
        prefix, suffix = digest[:5], digest[5:]
        try:
            body = self.fetcher(prefix)
        except Exception:  # network failure: fail open, see module docstring
            logger.warning("pwned-range lookup unavailable; breach check skipped")
            return None
        for line in body.splitlines():
            candidate, _, count = line.partition(":")
            if candidate.strip() == suffix:
                return int(count.strip() or 0)
        return 0

    def validate(self, password: str, user: Any = None) -> None:
        count = self.times_breached(password)
        if count is not None and count >= self.min_count:
            raise ValidationError(
                _("This password has appeared in a data breach. Choose a different one."),
                code="password_breached",
            )

    def get_help_text(self) -> str:
        return _("Your password must not appear in known data breaches.")
