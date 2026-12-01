# ADR-0027: Design-token pipeline (Style Dictionary) and the palette checker

- **Status:** Accepted (1 Dec 2026; recommended in the S0.6 research, no objection)
- **Evidence:** [S0.6_RESEARCH.md §5–6](../delivery/slices/S0.6_RESEARCH.md)

## Decision

1. **Tokens are built with Style Dictionary 5** (Apache-2.0) from DTCG 2025.10 files (`*.tokens.json`):
   - CSS variables for light, dark, system and the Arabic type scale;
   - typed constants when needed;
   - a Figma-variables path through standard DTCG tooling.

   Output is verified equal, variable for variable, to the previous generator's output at the switch.
2. **The chart-palette checker stays ours.** It matches the published reference figures exactly. culori applies the Machado 2009 colour-vision model to gamma-encoded sRGB rather than linear RGB, so it overstates separation. Golden tests pin the published figures and the Machado matrices.
