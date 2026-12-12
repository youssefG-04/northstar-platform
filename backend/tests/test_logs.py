"""ST-SEC-02: logs carry no personal data, not even inside a database error or a traceback (kernel/logs.py)."""

import io
import logging
import logging.config
from collections.abc import Iterator

import pytest
from django.conf import settings
from django.db import IntegrityError, transaction

from contexts.iam.models import Identity
from kernel.logs import REDACTED, scrub

pytestmark = pytest.mark.django_db


@pytest.fixture
def written() -> Iterator[io.StringIO]:
    """What the configured console handler writes (pytest swaps logging out; the settings' own is put back)."""
    logging.config.dictConfig(settings.LOGGING)
    handler = next(h for h in logging.getLogger().handlers if h.get_name() == "console")
    assert isinstance(handler, logging.StreamHandler)
    out = io.StringIO()
    previous = handler.setStream(out)
    yield out
    handler.setStream(previous)


def test_ST_SEC_02_a_refused_write_is_logged_without_its_values(written: io.StringIO) -> None:
    Identity.objects.create_user("hana.adel@nile.example", None)
    try:
        with transaction.atomic():
            Identity.objects.create_user("hana.adel@nile.example", None)
    except IntegrityError:
        logging.getLogger("django.request").exception("Internal Server Error: %s", "/api/v1/people")
    text = written.getvalue()
    assert "Internal Server Error: /api/v1/people" in text
    assert "IntegrityError" in text
    assert "DETAIL:" in text
    assert "hana.adel" not in text
    assert "nile.example" not in text
    assert REDACTED in text


def test_ST_SEC_02_messages_lose_addresses_and_numbers_and_keep_ids(written: io.StringIO) -> None:
    logging.getLogger("contexts.crm").warning("could not reach %s on %s", "omar@delta.example", "+20 100 123 4567")
    assert written.getvalue().rstrip().endswith(f"could not reach {REDACTED} on {REDACTED}")
    kept = "export 019b76da-a800-723e-9a09-2c1f38da1707 failed after 200 rows"
    assert scrub(kept) == kept
    assert scrub("national id 29801011234567") == f"national id {REDACTED}"
