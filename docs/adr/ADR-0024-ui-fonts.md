# ADR-0024: UI fonts — Noto Sans Arabic and Noto Sans

- **Status:** Accepted (1 Dec 2026, user decision); confirmed with users in type test U4
- **Evidence:** [S0.6_RESEARCH.md §2](../delivery/slices/S0.6_RESEARCH.md)
- **Supersedes:** the IBM Plex proposal in DESIGN_SYSTEM §3

## Context

DESIGN_SYSTEM §3 requires tabular figures in grids, money, time and KPI tiles, and the Arabic UI defaults to Arabic-Indic digits. Measured on the shipped files, IBM Plex Sans Arabic's Arabic-Indic digits have 10 different widths, and `tnum` does not change that. Money columns cannot align.

## Decision

**Noto Sans Arabic + Noto Sans**, variable fonts, self-hosted (Fontsource, OFL-1.1). It is the only candidate with tabular Arabic-Indic and Western digits by default. Numeric cells keep `font-variant-numeric: tabular-nums`.

## Alternatives considered

| Option | Why not |
| --- | --- |
| IBM Plex | Arabic-Indic digits cannot be tabular |
| Vazirmatn | Tabular with `tnum`, but designed Persian-first |
| Readex Pro, Cairo, Rubik, Tajawal, Almarai | Proportional Arabic-Indic digits |

## Consequences

- A token change (`font.family.base`) plus new font files.
- Visual baselines are regenerated.
- Arabic vertical metrics are taller; the Arabic line-height tokens already allow for it.
