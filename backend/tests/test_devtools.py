"""Development tools: a browser test may fix the server's "now" per request; never with a malformed time."""

from datetime import UTC, datetime

from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory

from devtools.middleware import FixedNow
from kernel import clock


def seen() -> tuple[FixedNow, list[datetime]]:
    times: list[datetime] = []

    def view(request: HttpRequest) -> HttpResponse:
        times.append(clock.now())
        return HttpResponse("ok")

    return FixedNow(view), times


def test_a_request_may_fix_now() -> None:
    middleware, times = seen()
    middleware(RequestFactory().get("/", headers={"X-NS-Fixed-Now": "2026-11-20T10:00:00+00:00"}))
    assert times == [datetime(2026, 11, 20, 10, tzinfo=UTC)]
    middleware(RequestFactory().get("/"))
    assert times[1] != times[0]  # without the header, the real clock


def test_a_time_without_its_offset_is_refused() -> None:
    middleware, times = seen()
    for value in ("2026-11-20T10:00:00", "tomorrow"):
        assert middleware(RequestFactory().get("/", headers={"X-NS-Fixed-Now": value})).status_code == 400
    assert times == []
