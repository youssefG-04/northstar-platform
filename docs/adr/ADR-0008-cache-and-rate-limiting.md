# ADR-0008: Cache, rate limiting and short-lived state on Valkey

- **Status:** Accepted (Gate 4 proposal)

## Decision

We use a managed **Valkey** service, protocol-compatible with Redis, for:

- caching of permission-resolved lookups, with tenant- and membership-prefixed keys and a short time-to-live;
- **distributed rate limiting**: login, API tokens, AI calls (fixes the legacy in-memory throttle, TD-05);
- short locks;
- WebSocket fan-out, if it is introduced later.

It is **never the system of record**, and **never used for sessions that cannot be lost** without a fallback. Server-side sessions live in PostgreSQL, or in the cache backed by the database.

## Alternatives considered

| Option | Why not |
| --- | --- |
| Redis | 2024 licence change; Valkey is the BSD-licensed fork with managed support |
| Memcached | No rate-limit or lock primitives |

## Consequences

A cache-invalidation discipline is needed: role or membership changes clear that membership's cached keys.
