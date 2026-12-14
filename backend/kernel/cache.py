"""The cache on Valkey, which never takes a request down (RELIABILITY_AND_DR_PLAN §2; ADR-0008, ADR-0056).

The S1.13 part 4 game day stopped Valkey and every API request failed with 500: the permissions of the person signed
in are cached there, and allauth keeps its sign-in limits there. Nothing in the cache is a record (ADR-0008), so when
Valkey cannot be reached the cache behaves as an empty one that keeps nothing: reads miss and are answered from the
database, and `add` succeeds, so every limit kept in the cache is open, as ADR-0052 and ADR-0055 decided for theirs.
Calls give up after half a second, and the outage is logged at most once every ten seconds.
"""

import logging
import time
from typing import Any

import redis
from django.core.cache.backends.base import DEFAULT_TIMEOUT
from django.core.cache.backends.redis import RedisCache

log = logging.getLogger(__name__)
QUIET_SECONDS = 10.0
_warned = 0.0


def outage(logger: logging.Logger, message: str, *args: object) -> None:
    """Log that Valkey cannot be reached, at most once every QUIET_SECONDS for the whole process: during an outage
    every request would otherwise log its own traceback."""
    global _warned
    if time.monotonic() - _warned >= QUIET_SECONDS:
        _warned = time.monotonic()
        logger.warning(message, *args, exc_info=True)


def _unavailable(operation: str) -> None:
    outage(log, "cache unavailable (%s): answered as an empty cache", operation)


class TolerantRedisCache(RedisCache):
    def add(self, key: Any, value: Any, timeout: Any = DEFAULT_TIMEOUT, version: Any = None) -> bool:
        try:
            return bool(super().add(key, value, timeout, version))
        except redis.RedisError:
            _unavailable("add")
            return True  # as if the key were free: a limit kept in the cache is open

    def get(self, key: Any, default: Any = None, version: Any = None) -> Any:
        try:
            return super().get(key, default, version)
        except redis.RedisError:
            _unavailable("get")
            return default

    def set(self, key: Any, value: Any, timeout: Any = DEFAULT_TIMEOUT, version: Any = None) -> None:
        try:
            super().set(key, value, timeout, version)
        except redis.RedisError:
            _unavailable("set")

    def touch(self, key: Any, timeout: Any = DEFAULT_TIMEOUT, version: Any = None) -> bool:
        try:
            return bool(super().touch(key, timeout, version))
        except redis.RedisError:
            _unavailable("touch")
            return False

    def delete(self, key: Any, version: Any = None) -> bool:
        try:
            return bool(super().delete(key, version))
        except redis.RedisError:
            _unavailable("delete")
            return False

    def get_many(self, keys: Any, version: Any = None) -> dict[Any, Any]:
        try:
            return dict(super().get_many(keys, version))
        except redis.RedisError:
            _unavailable("get_many")
            return {}

    def has_key(self, key: Any, version: Any = None) -> bool:
        try:
            return bool(super().has_key(key, version))
        except redis.RedisError:
            _unavailable("has_key")
            return False

    def incr(self, key: Any, delta: int = 1, version: Any = None) -> int:
        try:
            return int(super().incr(key, delta, version))
        except redis.RedisError:
            _unavailable("incr")
            return delta  # as if counting from nothing: under every limit

    def set_many(self, data: Any, timeout: Any = DEFAULT_TIMEOUT, version: Any = None) -> list[Any]:
        try:
            return list(super().set_many(data, timeout, version))
        except redis.RedisError:
            _unavailable("set_many")
            return list(data)

    def delete_many(self, keys: Any, version: Any = None) -> None:
        try:
            super().delete_many(keys, version)
        except redis.RedisError:
            _unavailable("delete_many")

    def clear(self) -> None:
        try:
            super().clear()
        except redis.RedisError:
            _unavailable("clear")
