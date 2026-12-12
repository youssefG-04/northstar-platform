"""ST-DOS-01: API rate limits per person and per organization, and statement timeouts (MULTI_TENANCY_DESIGN §5)."""

import json
import types
import uuid
from typing import Any

import pytest
from django.db import OperationalError, connection
from django.http import HttpRequest, HttpResponse
from django.test import Client, RequestFactory

from contexts.tenancy import services as tenancy
from kernel import ratelimit
from kernel.jobs import tenant_task
from kernel.middleware import TenantTransactionMiddleware
from kernel.tenancy import tenant_job
from tests.support import World, add_member, problem_code, sign_in

pytestmark = pytest.mark.django_db


@pytest.fixture
def still(monkeypatch: pytest.MonkeyPatch) -> None:
    """One instant, so a test never crosses a minute's window."""
    monkeypatch.setattr(ratelimit, "time", types.SimpleNamespace(time=lambda: 1_800_000_010.0))


def _person(organization_id: uuid.UUID) -> Client:
    identity, membership_id = add_member(organization_id, "team_member")
    return sign_in(Client(), identity, membership_id, organization_id)


def test_ST_DOS_01_one_person_is_limited_per_minute(settings: Any, still: None, worlds: tuple[World, World]) -> None:
    settings.NS_RATE_LIMITS = {"membership": 3, "organization": 100}
    organization = worlds[0].organization_id
    busy, other = _person(organization), _person(organization)
    assert [busy.get("/api/v1/me").status_code for _ in range(3)] == [200, 200, 200]
    refused = busy.get("/api/v1/me")
    assert (refused.status_code, problem_code(refused), refused["Retry-After"]) == (429, "rate_limited", "51")
    assert other.get("/api/v1/me").status_code == 200  # someone else in the organization is not held back


def test_ST_DOS_01_one_organization_is_limited_per_minute(
    settings: Any, still: None, worlds: tuple[World, World]
) -> None:
    settings.NS_RATE_LIMITS = {"membership": 100, "organization": 4}
    organization = worlds[0].organization_id
    people = [_person(organization), _person(organization)]
    assert [people[n % 2].get("/api/v1/me").status_code for n in range(4)] == [200, 200, 200, 200]
    assert people[0].get("/api/v1/me").status_code == 429
    assert _person(worlds[1].organization_id).get("/api/v1/me").status_code == 200


def test_ST_DOS_01_the_limiter_never_takes_the_service_down(
    settings: Any, still: None, monkeypatch: pytest.MonkeyPatch, worlds: tuple[World, World]
) -> None:
    settings.NS_RATE_LIMITS = {"membership": 1, "organization": 1}
    person = _person(worlds[0].organization_id)

    def unreachable(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("valkey is down")

    monkeypatch.setattr("kernel.ratelimit.cache.incr", unreachable)
    assert [person.get("/api/v1/me").status_code for _ in range(3)] == [200, 200, 200]


def test_ST_DOS_01_a_slow_statement_is_cancelled_in_a_request(settings: Any) -> None:
    settings.NS_TENANT_RESOLVER = "tests.support.header_resolver"
    settings.NS_STATEMENT_TIMEOUT_MS = 50
    organization = tenancy.create_organization("Slow Query").id

    def slow(request: HttpRequest) -> HttpResponse:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_sleep(0.5)")
        return HttpResponse("done")

    request = RequestFactory().get("/api/v1/anything", headers={"X-Test-Org": str(organization)})
    with pytest.raises(OperationalError, match="statement timeout"):
        TenantTransactionMiddleware(slow)(request)


def test_ST_DOS_01_jobs_have_a_longer_statement_timeout(settings: Any) -> None:
    settings.NS_JOB_STATEMENT_TIMEOUT_MS = 60_000
    organization = tenancy.create_organization("Night Jobs").id

    def shown() -> str:
        with connection.cursor() as cursor:
            cursor.execute("SHOW statement_timeout")
            return str(cursor.fetchone()[0])

    @tenant_job
    def job(*, organization_id: uuid.UUID) -> str:
        return shown()

    def in_a_task() -> str:
        return shown()

    task = tenant_task("tests.limits.statement_timeout")(in_a_task)
    assert job(organization_id=organization) == "1min"
    assert task.apply(kwargs={"organization_id": str(organization)}).get() == "1min"


def test_ST_DOS_01_a_cancelled_statement_answers_busy_not_an_error(settings: Any) -> None:
    from northstar.api import _cancelled

    settings.NS_STATEMENT_TIMEOUT_MS = 50
    organization = tenancy.create_organization("Busy Answer").id

    def slow(request: HttpRequest) -> HttpResponse:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_sleep(0.5)")
        except OperationalError as error:
            return _cancelled(request, error)
        return HttpResponse("done")

    request = RequestFactory().get("/api/v1/anything", headers={"X-Test-Org": str(organization)})
    settings.NS_TENANT_RESOLVER = "tests.support.header_resolver"
    response = TenantTransactionMiddleware(slow)(request)
    assert isinstance(response, HttpResponse)
    assert (response.status_code, json.loads(response.content)["code"], response["Retry-After"]) == (503, "busy", "5")
    with pytest.raises(OperationalError, match="other"):
        _cancelled(request, OperationalError("other"))
