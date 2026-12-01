# ADR-0028: Local and CI stand-ins for cell services

- **Status:** Accepted (1 Dec 2026, technical decision taken in S0.7; production services are unchanged)
- **Related:** [ADR-0007](ADR-0007-background-jobs-and-events.md) (Celery + SQS, outbox), [ADR-0009](ADR-0009-file-storage.md) (S3, malware scan, signed URLs), [ADR-0010](ADR-0010-cloud-hosting-and-cells.md) (cells)

## Context

S0.7 needs object storage, a queue, a malware scanner and an SMTP server. The cells will use Amazon S3, SQS, SES and a ClamAV worker. Development and CI need free, local stand-ins that speak the same protocols, so that the tests exercise the code paths production runs: pre-signed POST policies, signed GET URLs, SQS messages and clamd's INSTREAM. Mocks would not do this.

## Decision

| Cell service | Local and CI stand-in | Version | Why |
| --- | --- | --- | --- |
| Amazon S3 | **SeaweedFS** (S3 gateway, authentication on) | 4.56 | Apache-2.0 and actively maintained. A spike showed it enforces every pre-signed POST condition that our security tests rely on: `content-length-range` (400), `Content-Type` (403), expiry and tampering (403), and response header overrides on signed GETs |
| Amazon SQS | **ElasticMQ** (native image) | 1.7.1 | Apache-2.0, SQS-compatible, starts in about a second; Celery's SQS transport works against it unchanged |
| Malware scanner | **ClamAV**, the production engine itself | 1.5.5-debian | The `-debian` tag is multi-architecture (the plain tag is amd64 only) and bundles signatures, so CI needs no update step |
| Amazon SES (SMTP) | **Mailpit** | v1.34.1 | MIT. Catches every message, with a web UI on :8025 and an API that smoke tests can query |

All four are in `infra/docker-compose.yml`. CI runs ElasticMQ and ClamAV as service containers. SeaweedFS starts in a step, because it needs its configuration file from the checkout.

## Alternatives considered

| Option | Why not |
| --- | --- |
| MinIO | The community edition no longer ships images, and its repository is archived. A frozen server would accumulate unpatched CVEs |
| LocalStack (S3 + SQS + SES in one) | Since March 2026 it requires an auth token, even for the free tier. That is an account dependency in CI, against the free-only rule |
| Moto / in-process mocks | Does not enforce pre-signed POST policies the way S3 does, so ST-FILE-02 and ST-FILE-03 would pass without proving anything |
| Celery's in-memory or Redis broker locally | Leaves SQS-specific behaviour (visibility timeout, JSON-only bodies, queue prefixes) untested until production |

## Consequences

- `make up` starts seven containers. ClamAV needs about 1.5 GB of memory, because it loads its signatures.
- The S3 credentials in `infra/seaweedfs/s3.json` are development-only values, and the file says so.
- Differences that remain against AWS:
  - SSE-KMS is accepted but not meaningfully enforced locally.
  - S3 cannot add `X-Content-Type-Options: nosniff` through a pre-signed URL. It belongs at the edge (CloudFront response headers policy) when the cells are built.
- ADR-0009 names MinIO as a possible S3-compatible store for an Egypt cell. Given its state, that option should be re-evaluated if such a cell is needed (SeaweedFS, Ceph RGW or Huawei OBS).
