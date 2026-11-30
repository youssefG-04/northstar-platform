# ADR-0020: Internationalization — Arabic and English with RTL

- **Status:** Accepted (Gate 4 proposal)

## Decision

- **Frontend:**
  - FormatJS with ICU MessageFormat, covering the six Arabic plural categories.
  - `Intl` for numbers, dates and currencies; tenant and user locale settings choose Western or Arabic-Indic digits, and Hijri display is optional (KSA).
  - The `dir` attribute is set at the root.
  - **CSS logical properties only**, enforced by lint; a mirrored icon set where direction matters.
- **Backend:** Django i18n (gettext) for emails, PDFs, errors and notifications. Localized error messages are keyed by stable codes.
- **Bilingual content in the data model:**
  - User-entered names that appear in client-facing documents have `ar` and `en` variants: company, service, legal entity, line descriptions.
  - They are stored as typed columns or a translations table, not as untyped JSON.
  - Documents render in the client's chosen language.
- **PDF:** HTML templates rendered by WeasyPrint with HarfBuzz shaping and embedded Arabic fonts. A spike validates mixed-direction invoices before R1 billing (fallback: headless Chromium).
- **Translation workflow:** source strings in English. Arabic is translated professionally, not machine-only, for UI and legal text. Missing translations fail CI for both locales.

## Consequences

Parity is a build requirement (NFR-I18N-01), at the cost of translation effort.
