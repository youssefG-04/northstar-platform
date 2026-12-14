"""S1.13 part 5: the pilot rehearsal's check (devtools.pilot). After a legacy import, one person of each role signs in
for the first time as people will (MIGRATION_STRATEGY §7 step 5), and opens their pages. The whole rehearsal runs
with `make pilot-rehearsal` against the legacy database; here its check runs on the importer tests' small agency."""

import uuid
from pathlib import Path

import pytest

from devtools import pilot
from tests.legacy_interchange import Legacy, imported

pytestmark = pytest.mark.django_db


def test_every_imported_role_signs_in_for_the_first_time_and_reads_its_pages(tmp_path: Path) -> None:
    outcome = imported(legacy := Legacy(tmp_path / "interchange"))
    results, problems = pilot.check(uuid.UUID(legacy.org), outcome.counts)
    assert problems == []
    assert {"owner", "hr_manager", "agency_admin", "team_lead", "team_member"} <= set(results)
    owner = results["owner"]["steps"]
    assert owner["first sign-in asks to confirm the address"]  # no address is taken as verified
    assert (owner["two-factor required"], owner["two-factor enrolled"], owner["two-factor still required"]) == (
        True,
        200,
        False,
    )
    assert results["owner"]["pages"]["people"]["count"] == outcome.counts["profiles"]
    assert not results["team_member"]["steps"]["two-factor required"]


def test_the_check_says_what_an_imported_person_could_not_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outcome = imported(legacy := Legacy(tmp_path / "interchange"))
    monkeypatch.setitem(pilot.PAGES, "home", "/api/v1/no-such-page")
    monkeypatch.setitem(pilot.PAGES, "projects", "/api/v1/projects?filter[status]=archived")  # an empty list
    _, problems = pilot.check(uuid.UUID(legacy.org), {**outcome.counts, "projects": 3})
    assert "owner: home answered 404" in problems
    assert "owner: projects is empty, 3 loaded" in problems


def test_no_password_leaves_the_mac_during_the_rehearsal() -> None:
    assert pilot.offline_range("ABCDE") == ""
    assert all(
        v["OPTIONS"]["fetcher"] == "devtools.pilot.offline_range"
        for v in pilot._validators()
        if v["NAME"].endswith("BreachedPasswordValidator")
    )
