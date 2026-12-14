"""ST-DOS-01: API rate limits per person and per organization, and statement timeouts (MULTI_TENANCY_DESIGN §5)."""

import json
import threading
import time
import types
import uuid
from typing import Any

import pytest
import redis
from django.db import OperationalError, connection
from django.http import HttpRequest, HttpResponse
from django.test import Client, RequestFactory

from contexts.tenancy import services as tenancy
from kernel import ratelimit
from kernel.jobs import tenant_task
from kernel.middleware import TenantTransactionMiddleware
from kernel.tenancy import tenant_job
from tests.support import PASSWORD, World, add_member, problem_code, sign_in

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


def test_ST_DOS_02_one_organization_has_a_few_requests_served_at_once(
    settings: Any, worlds: tuple[World, World]
) -> None:
    settings.NS_ORG_IN_FLIGHT, settings.NS_ORG_WAITING = 1, 0
    organization = worlds[0].organization_id
    person = _person(organization)
    assert [person.get("/api/v1/me").status_code for _ in range(2)] == [200, 200]  # one at a time: each one is served
    serving = ratelimit.take(organization, 1)  # another of the organization's requests, still being served
    assert serving
    refused = person.get("/api/v1/me")
    assert (refused.status_code, problem_code(refused), refused["Retry-After"]) == (429, "rate_limited", "1")
    assert _person(worlds[1].organization_id).get("/api/v1/me").status_code == 200  # other organizations are served
    ratelimit.leave(organization, serving)
    assert person.get("/api/v1/me").status_code == 200

    ratelimit.take(organization, 1, now=time.time() - ratelimit.IN_FLIGHT_STALE - 1)  # its process died long ago
    assert person.get("/api/v1/me").status_code == 200


def test_ST_DOS_02_a_request_over_the_limit_waits_a_moment_for_a_place(
    settings: Any, worlds: tuple[World, World]
) -> None:
    settings.NS_ORG_IN_FLIGHT, settings.NS_ORG_WAITING, settings.NS_ORG_WAIT_SECONDS = 1, 1, 0.5
    organization = worlds[0].organization_id
    person = _person(organization)
    serving = ratelimit.take(organization, 1)
    assert serving
    threading.Timer(0.1, ratelimit.leave, (organization, serving)).start()  # it ends while the next one waits
    assert person.get("/api/v1/me").status_code == 200

    serving = ratelimit.take(organization, 1)
    assert serving
    began = time.monotonic()
    assert person.get("/api/v1/me").status_code == 429  # no place within the wait
    assert time.monotonic() - began >= 0.5

    ratelimit._valkey().zadd(ratelimit.waiting_key(organization), {"someone waiting": time.time()})
    began = time.monotonic()
    assert person.get("/api/v1/me").status_code == 429  # the waiting places are taken: refused at once
    assert time.monotonic() - began < 0.5
    ratelimit.leave(organization, serving)


def test_ST_DOS_02_requests_waiting_for_a_place_are_served_in_turn(settings: Any, worlds: tuple[World, World]) -> None:
    organization = worlds[0].organization_id
    waiting = ratelimit._valkey()
    waiting.zadd(ratelimit.waiting_key(organization), {"first": time.time() - 0.2, "second": time.time() - 0.1})
    assert ratelimit.take(organization, 2) is None  # just arrived: two places free, but two requests wait before it
    assert ratelimit.take(organization, 1, waiter="second") is None  # one place: "first" has waited longer
    first = ratelimit.take(organization, 1, waiter="first")
    assert first
    waiting.zrem(ratelimit.waiting_key(organization), "first")
    assert ratelimit.take(organization, 2, waiter="second")
    waiting.zrem(ratelimit.waiting_key(organization), "second")
    assert ratelimit.take(organization, 3)  # nobody waits: taken at once
    waiting.delete(ratelimit.in_flight_key(organization))


def test_ST_DOS_02_the_in_flight_limit_never_takes_the_service_down(
    settings: Any, monkeypatch: pytest.MonkeyPatch, worlds: tuple[World, World]
) -> None:
    settings.NS_ORG_IN_FLIGHT = 1
    person = _person(worlds[0].organization_id)

    class Down:
        def __getattr__(self, name: str) -> Any:
            raise redis.ConnectionError("valkey is down")

    monkeypatch.setattr("kernel.ratelimit._valkey", Down)
    assert [person.get("/api/v1/me").status_code for _ in range(3)] == [200, 200, 200]


def test_people_keep_working_while_valkey_is_down(settings: Any, worlds: tuple[World, World]) -> None:
    """The S1.13 part 4 game day: with Valkey stopped every request failed (ADR-0056)."""
    person = _person(worlds[0].organization_id)
    assert person.get("/api/v1/me").status_code == 200  # permissions cached
    settings.CACHES = {"default": {**settings.CACHES["default"], "LOCATION": "redis://127.0.0.1:1/0"}}  # nobody there
    for path in ("/api/v1/me", "/api/v1/home", "/api/v1/notifications?limit=20"):
        assert person.get(path).status_code == 200, path
    confirmed = person.post(
        "/_allauth/browser/v1/auth/reauthenticate", json.dumps({"password": PASSWORD}), content_type="application/json"
    )
    assert confirmed.status_code == 200  # allauth's limits are kept in the cache too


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
