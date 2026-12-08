"""Development only: a request may fix "now", so browser tests see the day the e2e seed was written for.

Installed only by the dev settings, and only when NS_ALLOW_FIXED_NOW=1 (the browser-test servers set it). Never in a
cell: production settings do not include the devtools app.
"""

from collections.abc import Callable
from datetime import datetime

from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest

from kernel import clock

HEADER = "X-NS-Fixed-Now"


class FixedNow:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        value = request.headers.get(HEADER)
        if not value:
            return self.get_response(request)
        try:
            at = datetime.fromisoformat(value)
            frozen = clock.FrozenClock(at)
        except ValueError:
            return HttpResponseBadRequest(f"{HEADER} must be an ISO 8601 time with its offset")
        with clock.use_clock(frozen):
            return self.get_response(request)
