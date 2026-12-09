# ADR-0043: Local only, with no cloud hosting, for now

- **Status:** Accepted (8 Dec 2026, by the user).
- **Context documents:** ADR-0028 (local stand-ins for cloud services); ADR-0015 (AI provider adapter); ADR-0042 (production infrastructure, kept and not activated); IMPLEMENTATION_ROADMAP §3 and §7.

## Decision

1. **Northstar runs entirely on the developer's Mac for now, with no cloud hosting costs.** No AWS accounts are created, nothing is deployed, and no domains are bought.
2. **Every service the product needs runs locally in Docker** (`make up`):
   - PostgreSQL 17 and PgBouncer;
   - Valkey (cache, locks, rate limits);
   - ElasticMQ (queues, in place of SQS);
   - SeaweedFS (files, in place of S3);
   - ClamAV (malware scanning);
   - Mailpit (every e-mail is caught locally; nothing leaves the Mac).
3. **The production infrastructure code is kept but not activated.** The OpenTofu modules, production images and deployment workflow stay in the repository. The workflow does nothing until the repository variable `DEPLOY_ENABLED` is set to `true`. Local development never needs them.
4. **Scope does not shrink.** Every R1 and later feature is built and tested locally. Where a feature normally calls a paid service, it does so through an adapter with a free local implementation. The paid service is switched on by configuration later, without changing the feature.
5. **The table below is the single list of external paid services.** A new one is added here before it is used.

## External services and their local alternatives

| Need | Paid or external service (production design) | Free local alternative | State |
| --- | --- | --- | --- |
| Hosting, database, cache, queues, files | AWS: ECS, RDS, ElastiCache, SQS, S3 | Docker on the Mac (`make up`, `make dev`) | In use |
| Domains and TLS certificates | A bought domain, ACM | `localhost` | In use |
| E-mail to people | Amazon SES | Mailpit: open http://127.0.0.1:8025 to read every message | In use. Real delivery to outside inboxes needs an SMTP account; any provider's settings plug into `NS_SMTP_*` |
| Malware scanning | ClamAV in the cell | ClamAV in Docker | In use |
| Backups and restore | RDS snapshots and point-in-time recovery | `make db-backup`, `make db-restore` | In use |
| Continuous integration | GitHub Actions, within GitHub's free allowance | `make ci` and `make gate` run every gate on the Mac | In use |
| Error tracking | Sentry | Errors in the terminal logs; GlitchTip (open source, Sentry-compatible) in Docker if needed | Added with S1.13 hardening |
| Metrics and traces | CloudWatch, OpenTelemetry backend | Grafana `otel-lgtm` image (open source) in Docker | Added with S1.13 hardening |
| AI assistant and agents (S1.11) | Claude API, paid per token | A local provider behind the same adapter (ADR-0015): Ollama with open-weights models. Claude is used when an API key is configured (`NS_AI_CLAUDE_KEY`) and the Owner chooses it | Assistant built in S1.11 part 1 with both providers (ADR-0045); agents with proposals in part 2 |
| AI receipt reading | Claude vision | A local vision model through Ollama, with Tesseract OCR (open source) as the fallback | Built in S1.11 |
| Egyptian e-invoicing submission (N-8) | The tax authority's system through a signing provider and an e-seal (X2) | Registration by hand (S1.8), and a simulated provider for tests and demos | **Genuinely external**: a legally valid submission needs the provider and an e-seal |
| Online payment of subscriptions | A payment provider | Not needed in R1 (already in R2 by plan). Clients' invoices are settled by recording payments | R2 |

### What genuinely needs a paid or external service

- **Submitting real e-invoices to the Egyptian Tax Authority.** Everything else in e-invoicing works locally.
- **Delivering e-mail to real inboxes.** Locally every message is caught by Mailpit.
- **Claude-level AI quality.** Local models run the same features, but they answer less well, especially in Arabic and in multi-step agent work. The evaluation suite (AI_GOVERNANCE_AND_EVALUATION) reports both providers' results side by side.
- **Letting people outside this Mac use Northstar** (pilot agencies, their clients). That needs hosting, which ADR-0042 already describes.

## Consequences

- The R0 exit criteria that mentioned staging become local:
  - "deployed on staging" becomes "runs with `make dev`";
  - "restore drill" becomes a `make db-restore` drill on the Mac.

  The cloud versions return when hosting is approved.
- X4 (AWS accounts and domains) is no longer on the critical path. X1 (the legal opinion) still decides where data and AI processing may live, but only before going live.
- Local AI models need disk space and memory: a 7–8B model needs about 5 GB of disk. The Mac had about 11 GB free on 8 Dec 2026.
