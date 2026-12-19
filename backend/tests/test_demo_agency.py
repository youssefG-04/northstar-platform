"""`make demo` (devtools demo_agency): it rebuilds only a database whose name ends in "_demo"."""

import pytest
from django.core.management import CommandError

from devtools.management.commands.demo_agency import Command


def test_demo_agency_refuses_any_database_but_a_demo_one(tmp_path):
    out = tmp_path / "seed.json"
    with pytest.raises(CommandError, match="refusing to reset"):
        Command().handle(out=str(out))  # the test database is not a demo one
    assert not out.exists()
