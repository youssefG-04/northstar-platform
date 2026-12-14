"""API rate limits per membership and per organization (ST-DOS-01; MULTI_TENANCY_DESIGN §5, SECURITY_CONTROLS SC-09).

Fixed one-minute windows counted in Valkey. One person cannot flood the API, and one organization cannot take more
than its share. Logins have their own, stricter limits (allauth, ST-AUTHN-01); exports run one at a time and AI
questions have a monthly cap and a few at once. When Valkey cannot be reached the request goes through: a limit
protects the service and never takes it down.

A count a minute does not bound what the requests cost: PT-4 showed one organization taking every thread of the cell
and the database with heavy reads while under its 6,000 a minute (S1.13 part 3c, ST-DOS-02). So an organization may
also have at most NS_ORG_IN_FLIGHT requests being served at once across the cell, counted in Valkey (a sorted set of
the requests in flight). One more waits up to NS_ORG_WAIT_SECONDS for a place, in turn, with at most NS_ORG_WAITING of
the organization's requests waiting: a busy moment is delayed, not refused, and a flood holds at most the in-flight and
the waiting ones of the API's threads. Beyond that it is answered 429. A request that has run longer than
IN_FLIGHT_STALE seconds no longer counts: its process died, or it is a question to the assistant, which has its own
limit. 0 turns it off (development and tests).
"""

import logging
import time
import uuid
from collections.abc import Callable, Iterable
from contextlib import suppress
from functools import cache as once

import redis
from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponseBase
from django.utils.module_loading import import_string

from .problems import Problem, problem_response

log = logging.getLogger(__name__)
WINDOW = 60  # seconds
IN_FLIGHT_STALE = 120  # seconds after which a request in flight no longer counts
WAIT_STEP = 0.01  # seconds between two looks for a free place
Keys = Callable[[HttpRequest], Iterable[tuple[str, uuid.UUID]]]  # ("membership" | "organization", id)


def over(keys: Iterable[tuple[str, uuid.UUID]], now: float | None = None) -> int | None:
    """Count one request for each key; the seconds until the window ends when one is over its limit."""
    limits: dict[str, int] = settings.NS_RATE_LIMITS
    moment = time.time() if now is None else now
    window = int(moment // WINDOW)
    blocked = False
    try:
        for scope, key in keys:
            name = f"rate:{scope}:{key}:{window}"
            cache.add(name, 0, WINDOW + 5)
            if cache.incr(name) > limits[scope]:
                blocked = True
    except Exception:
        log.warning("rate limiter unavailable", exc_info=True)
        return None
    return int(WINDOW - moment % WINDOW) + 1 if blocked else None


def in_flight_key(organization_id: uuid.UUID) -> str:
    return f"ns:{organization_id}:in-flight"


def waiting_key(organization_id: uuid.UUID) -> str:
    return f"ns:{organization_id}:in-flight-waiting"


@once
def _valkey() -> redis.Redis:
    """The cache's Valkey, for the sorted sets Django's cache cannot keep; quick to give up when it is down."""
    location = str(settings.CACHES["default"]["LOCATION"])
    return redis.Redis.from_url(location, socket_timeout=0.5, socket_connect_timeout=0.5)


def _join(key: str, token: str, limit: int, moment: float, stale: float) -> bool:
    """Add the token to a sorted set unless `limit` are already in it (those older than `stale` seconds are dropped)."""
    pipe = _valkey().pipeline()
    pipe.zremrangebyscore(key, 0, moment - stale)
    pipe.zadd(key, {token: moment})
    pipe.zcard(key)
    pipe.expire(key, int(stale) + 1)
    if int(pipe.execute()[2]) <= limit:
        return True
    _valkey().zrem(key, token)
    return False


# One atomic try at a place among an organization's requests in flight, first come first served: a request that has
# just arrived takes one only when none of the organization's requests is waiting, and a waiting one only when the
# places free are more than the requests that have waited longer.
TAKE = """
local in_flight, waiting = KEYS[1], KEYS[2]
local token, limit, now, stale = ARGV[1], tonumber(ARGV[2]), tonumber(ARGV[3]), tonumber(ARGV[4])
local waiter, waiting_stale = ARGV[5], tonumber(ARGV[6])
redis.call('ZREMRANGEBYSCORE', in_flight, 0, now - stale)
redis.call('ZREMRANGEBYSCORE', waiting, 0, now - waiting_stale)
local free = limit - redis.call('ZCARD', in_flight)
if free <= 0 then return 0 end
local ahead = redis.call('ZCARD', waiting)
if waiter ~= '' then
  local rank = redis.call('ZRANK', waiting, waiter)
  if rank then ahead = rank end
end
if ahead >= free then return 0 end
redis.call('ZADD', in_flight, now, token)
redis.call('EXPIRE', in_flight, math.floor(stale) + 1)
return 1
"""


def _waiting_stale() -> float:
    return float(settings.NS_ORG_WAIT_SECONDS) + 5  # a waiting entry its process left behind stops counting


def take(organization_id: uuid.UUID, limit: int, now: float | None = None, waiter: str = "") -> str | None:
    """One try at a place among the organization's requests in flight: its token, or None when there is none for it
    (`waiter`, the request's entry among those waiting, when it is one of them). An empty token when Valkey cannot be
    reached: the request goes through, uncounted."""
    token = uuid.uuid4().hex
    moment = time.time() if now is None else now
    try:
        taken = _valkey().register_script(TAKE)(
            keys=[in_flight_key(organization_id), waiting_key(organization_id)],
            args=[token, limit, moment, IN_FLIGHT_STALE, waiter, _waiting_stale()],
        )
    except redis.RedisError:
        log.warning("in-flight limiter unavailable", exc_info=True)
        return ""
    return token if taken else None


def enter(organization_id: uuid.UUID, limit: int, waiting: int, wait_seconds: float) -> str | None:
    """A place among the organization's requests in flight, waiting up to `wait_seconds` for one, in turn, with at most
    `waiting` of its requests waiting at once; None when there is none."""
    token = take(organization_id, limit)
    if token is not None:
        return token
    if not waiting:
        log.warning("in-flight limit: %s refused", organization_id)
        return None
    queue, mine = waiting_key(organization_id), uuid.uuid4().hex
    try:
        if not _join(queue, mine, waiting, time.time(), _waiting_stale()):
            log.warning("in-flight limit: %s refused, the waiting places are taken", organization_id)
            return None
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            time.sleep(WAIT_STEP)
            token = take(organization_id, limit, waiter=mine)
            if token is not None:
                return token
        log.warning("in-flight limit: %s refused, no place within the wait", organization_id)
        return None
    except redis.RedisError:
        log.warning("in-flight limiter unavailable", exc_info=True)
        return ""
    finally:
        with suppress(redis.RedisError):
            _valkey().zrem(queue, mine)  # an entry left behind stops counting on its own


def leave(organization_id: uuid.UUID, token: str) -> None:
    if not token:
        return
    try:
        _valkey().zrem(in_flight_key(organization_id), token)
    except redis.RedisError:
        log.warning("in-flight request not removed; it stops counting on its own", exc_info=True)


def _refused(request: HttpRequest, wait: int) -> HttpResponseBase:
    response = problem_response(request, Problem("rate_limited"))
    response["Retry-After"] = str(wait)
    return response


class RateLimitMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response
        self.keys: Keys = import_string(settings.NS_RATE_KEYS)

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if not request.path.startswith(tuple(settings.NS_TENANT_PATH_PREFIXES)):
            return self.get_response(request)
        keys = list(self.keys(request))
        wait = over(keys)
        if wait is not None:
            return _refused(request, wait)
        organization = next((key for scope, key in keys if scope == "organization"), None)
        limit: int = settings.NS_ORG_IN_FLIGHT
        if organization is None or not limit:
            return self.get_response(request)
        token = enter(organization, limit, settings.NS_ORG_WAITING, settings.NS_ORG_WAIT_SECONDS)
        if token is None:
            return _refused(request, 1)
        try:
            return self.get_response(request)
        finally:
            leave(organization, token)
