# ADR-0018: Integrations — buy or partner versus build

- **Status:** Accepted (Gate 4 proposal). Vendor selections are pending.

| Integration | Decision | Rationale | Selection criteria |
| --- | --- | --- | --- |
| **E-invoicing: Egypt ETA (R1), Saudi ZATCA (R2)** | **Partner** with accredited providers through an internal `EInvoicingProvider` interface | Certification, signing and regulatory change are specialist work; R1 time-to-market | Accreditation in each country, API quality, SLA, data residency, price per document, Arabic support |
| **Ad and analytics data (Meta, Google Ads, GA4, TikTok, LinkedIn, Snapchat)** | **Partner** (connector or ETL vendor) through an internal `MetricsSource` interface. Daily facts land in our tables | Maintaining many changing APIs is a business in itself (Gate 2) | Channels covered, freshness, cost per connected account, region of processing, white-label OAuth |
| **Accounting (Xero, QuickBooks)** | **Build direct** integrations in R2. Unified accounting APIs are evaluated as an alternative for the regional long tail | Two dominant APIs; mapping control matters for correctness | — |
| **Regional accounting (e.g. Odoo, Zoho Books)** | Evaluate after the pilots | Demand unknown | — |
| **Calendar and email (Google, Microsoft)** | Build direct (official APIs) | Core to activity logging and time pre-fill | — |
| **E-signature** | Partner | Legal validity varies by country | — |
| **Payments (subscription billing; invoice pay links)** | Partner. The provider depends on the vendor's legal entity and markets (Stripe is not available to merchants in every MENA market; regional processors exist) | Decided with the company setup | — |
| **CRM sync (HubSpot, Pipedrive)** | Build direct (R2, "could") | — | — |

All integrations:

- store credentials in the secrets vault per tenant connection;
- map IDs through an external-ID table;
- are idempotent and observable (sync status shown to the tenant).
