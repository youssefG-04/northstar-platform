"""Logs without personal data (ST-SEC-02; SECURITY_ARCHITECTURE §7, PRIVACY: the personal-data catalogue).

Northstar never logs request bodies. What can still carry personal data into a log is an error message: the
database names the values behind a refused write ("Key (email)=(…) already exists"), and an exception's text can
quote what it was given. Every log handler scrubs the formatted message and traceback first: the database's details,
e-mail addresses, and long runs of digits (phone, identity and account numbers).
"""

import logging
import re

REDACTED = "[redacted]"
PATTERNS = (
    re.compile(r"(DETAIL:\s*).*"),  # PostgreSQL's detail line: the values of the refused row
    re.compile(r"(Key \()[^)]*\)=\([^)]*\)"),
    re.compile(r"()[\w.+-]+@[\w-]+(\.[\w-]+)+"),  # e-mail addresses
    re.compile(r"()\+?\d[\d -]{7,}\d"),  # phone, identity, account and card numbers
)


def scrub(text: str) -> str:
    for pattern in PATTERNS:
        text = pattern.sub(lambda m: f"{m.group(1)}{REDACTED}", text)
    return text


class ScrubFilter(logging.Filter):
    """Formats the record once, scrubbed, so no handler can write the original message or traceback."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = scrub(record.getMessage()), ()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = scrub(record.exc_text)
        if record.stack_info:
            record.stack_info = scrub(record.stack_info)
        return True
