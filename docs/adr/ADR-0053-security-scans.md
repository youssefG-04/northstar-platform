# ADR-0053: Security scans: infrastructure code, images and DAST

- **Status:** Proposed (12 Dec 2026, with slice S1.13 part 2, under the continuous-execution mode the user set on 3 Dec 2026). Its decisions (S1.13 decisions 12 to 18) wait for the user's confirmation.
- **Rules:** SECURITY_TEST_PLAN §2 and §4: ST-IAC-01, ST-SCA-02, ST-DAST-01; QUALITY_GATES G-REL-2.
- **Context documents:** ADR-0042 (deployment and infrastructure), ADR-0043 (local only), ADR-0052 (pilot security controls), S0.2's deferred checks, [R1_SECURITY_ACCEPTANCE](../security/R1_SECURITY_ACCEPTANCE.md).

## Context

S0.2 wrote the infrastructure code and the images, and deferred its heavier checks for lack of time on the machine. They were run once by hand on 8 Dec 2026 (EXECUTION_LOG, "S0.2 production code checked"):
- the OpenTofu format check and validation;
- actionlint, hadolint and shellcheck;
- the image builds and their smoke runs.

None of them was in the gate, so a later change could break them unnoticed. The Trivy scans of `infra/` and of the images, S0.2's IaC exit criterion, had never run. There was no DAST either.

## Decision

1. **All scanners are free, run in containers, and are pinned:**
   - OpenTofu 1.13.11;
   - Trivy 0.77.0, with its database in the `ns-trivy-cache` volume;
   - actionlint 1.7.12;
   - hadolint 2.16.1;
   - OWASP ZAP 2.17.1.
   Nothing new is installed on the machine.
2. **`make iac-scan` is part of `make ci`** (about 6 seconds). It runs:
   - `tofu fmt -check`;
   - Trivy's configuration scan of `infra/`, failing on medium severity and above;
   - actionlint on the workflows;
   - hadolint on both Dockerfiles.
3. **Accepted findings are listed with their reasons** in `infra/.trivyignore.yaml`; anything else fails:
   - **AWS-0104:** HTTPS and SMTP to any address, until the egress proxy names the hosts (ST-SSRF-02, R2);
   - **AWS-0053:** a public load balancer, admitting CloudFront only;
   - **AWS-0090:** the unversioned access-log bucket;
   - **AWS-0176:** no IAM database authentication, which a PgBouncer pool cannot use;
   - **AWS-0177:** staging without deletion protection.
4. **The tasks' outbound rule is narrowed.** It allowed every protocol to every address. Now:
   - outside the cell, only HTTPS (443) and SES's SMTP (587);
   - within the cell, TCP to the database, PgBouncer, Valkey and ClamAV.
5. **`make image-scan` builds the backend image and both apps' nginx images, and fails on any high or critical vulnerability that has a fix.** It writes a CycloneDX SBOM per image to `.local/sbom`. It is a release check (G-REL), not part of `make ci`: three builds take minutes. The first scan found:
   - Debian and Alpine packages behind their security updates, so both images now apply the updates at every build;
   - pip's bundled libraries in the backend image, so pip is removed from it (nothing is installed at run time).
6. **The apps' nginx image sends the same content security policy** as the edge and the browser tests (ADR-0052); `check:csp` keeps all three equal. That image is for a cell without a CDN, which is open while the region is decided (X1). It does not forward `/api` yet; that comes if such a cell is chosen.
7. **`make dast` runs ZAP's baseline, signed in, against the local stack** (G-REL-2 on "staging", ADR-0043):
   - it uses the browser tests' servers and sign-in in slot 1, with its own ports, database and cache;
   - ZAP reaches the servers as `host.docker.internal`, which the dev settings and the preview accept only while the scan runs;
   - the staff app is scanned as the Owner, the portal as a client user, and the API from its contract in safe mode (requests sent, answers inspected, no attacks);
   - the run fails on any high-risk alert, and the reports stay in `.local/dast`.
   It is a release check, as point 5.
8. **The first run (12 Dec 2026) found no high or medium alert.** Both apps passed 63 of ZAP's passive rules and the API 118. Every request was signed in: none was answered 401. The reads with placeholder ids were answered 422 or 404; every write was refused 403, because ZAP sends no CSRF token. The low alerts were:
   - fixed: no `Permissions-Policy` and no `Cross-Origin-Opener-Policy`. Both apps now send them, at the edge, in the preview and from nginx, and `check:csp` keeps all three equal. The policy's `trusted-types` now says `'none'`, as it always meant;
   - accepted: no `Cross-Origin-Embedder-Policy`, which would block the storage's images;
   - accepted: no `Cross-Origin-Resource-Policy`. The apps' files are public, and the API's answers need the session cookie, which is same-site;
   - accepted: `report-uri` is deprecated. Only the preview sends it, to collect the browser tests' violations;
   - accepted: the local API server names its version. A cell runs gunicorn behind the load balancer, so the first hosted scan rechecks it;
   - accepted: the CSV exports answer `text/csv`, as they should.

## Consequences

- A change to the infrastructure code or the workflows is scanned on every gate.
- Images pick up the distribution's security fixes at each build; a fixable high or critical vulnerability blocks a release.
- An active (attacking) scan is not run. It belongs to the third-party penetration test (ST-PEN-01, before GA). Writes are not exercised by ZAP; the API's own tests cover them (authorization, validation, audit coverage).
- The scans need Docker and about 4 minutes (DAST) and several minutes (images), so they run before a release, not on every change.
