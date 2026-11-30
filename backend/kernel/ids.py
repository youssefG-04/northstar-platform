"""Time-ordered UUIDv7 identifiers (DATABASE_ARCHITECTURE §1): globally unique across cells, B-tree friendly.

Monotonic within a process (RFC 9562 §6.2, method 1): ids created in the same millisecond use a 12-bit counter in
rand_a, so creation order equals sort order (outbox ordering, chronological keyset pages). If the counter overflows,
or the wall clock goes backwards, the timestamp is advanced by one millisecond instead of going back.
"""

import secrets
import threading
import time
import uuid

_lock = threading.Lock()
_last_ms = -1
_counter = 0
_COUNTER_MAX = 0xFFF


def uuid7() -> uuid.UUID:
    global _last_ms, _counter
    with _lock:
        ms = time.time_ns() // 1_000_000
        if ms > _last_ms:
            _last_ms, _counter = ms, secrets.randbits(11)  # leave headroom for increments in this millisecond
        else:
            _counter += 1
            if _counter > _COUNTER_MAX:
                _last_ms, _counter = _last_ms + 1, secrets.randbits(11)
        ms, counter = _last_ms, _counter
    value = ((ms & ((1 << 48) - 1)) << 80) | (0x7 << 76) | (counter << 64) | (0b10 << 62) | secrets.randbits(62)
    return uuid.UUID(int=value)
